"""Business logic connecting local sales/installments to Asaas charges."""

import logging
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache
from django.db import transaction as db_transaction
from django.utils import timezone
from django.utils.dateparse import parse_date

from finance.models import EntryType, Installment

from .client import AsaasClient, AsaasError
from .constants import DELETED_STATUS, EVENT_PAYMENT_DELETED, FINAL_STATUSES, PAID_STATUSES
from .models import AsaasCharge, WebhookEvent

logger = logging.getLogger(__name__)

EXTERNAL_REF_PREFIX = "installment:"


# --- customers -----------------------------------------------------------------

def customer_payload(client) -> dict:
    payload = {
        "name": client.name,
        "cpfCnpj": client.document,
        "externalReference": f"client:{client.pk}",
    }
    optional = {
        "email": client.email,
        "mobilePhone": client.phone,
        "postalCode": client.postal_code,
        "address": client.address,
        "addressNumber": client.address_number,
        "complement": client.complement,
    }
    payload.update({k: v for k, v in optional.items() if v})
    return payload


def ensure_customer(client, api: AsaasClient | None = None) -> str:
    """Return the client's Asaas customer id, creating the customer if needed."""
    if client.asaas_customer_id:
        return client.asaas_customer_id
    api = api or AsaasClient()
    data = api.create_customer(customer_payload(client))
    client.asaas_customer_id = data["id"]
    client.save(update_fields=["asaas_customer_id", "updated_at"])
    return client.asaas_customer_id


# --- charges -------------------------------------------------------------------

@dataclass
class ChargeResult:
    created: list = field(default_factory=list)
    errors: list = field(default_factory=list)


def chargeable_installments(transaction):
    """Pending installments of a sale that have no active Asaas charge."""
    if transaction.type != EntryType.SALE:
        return []
    return [
        inst
        for inst in transaction.installments.filter(status=Installment.Status.PENDING).order_by("number")
        if not any(c.is_active for c in inst.asaas_charges.all())
    ]


def charge_installments(transaction, billing_type: str, api: AsaasClient | None = None) -> ChargeResult:
    """Issue one Asaas charge per pending installment.

    One charge per installment (instead of an Asaas installment plan) keeps an
    exact 1:1 mapping with local installments, works for partially paid sales
    and keeps the local amounts and due dates. Past due dates are moved to
    today because Asaas does not accept them.
    """
    if transaction.client is None:
        raise AsaasError("Associe um cliente à venda antes de gerar cobranças.")
    api = api or AsaasClient()
    customer_id = ensure_customer(transaction.client, api)
    today = timezone.localdate()
    result = ChargeResult()
    for inst in chargeable_installments(transaction):
        due = max(inst.due_date, today)
        payload = {
            "customer": customer_id,
            "billingType": billing_type,
            "value": float(inst.amount),
            "dueDate": due.isoformat(),
            "description": f"{transaction.description} – parcela {inst.number}/{transaction.installments_count}",
            "externalReference": f"{EXTERNAL_REF_PREFIX}{inst.pk}",
        }
        try:
            data = api.create_payment(payload)
        except AsaasError as exc:
            # Earlier charges were already created remotely, so they are kept.
            result.errors.append(f"Parcela {inst.number}: {exc}")
            continue
        result.created.append(_save_charge(inst, data, billing_type))
    return result


def _save_charge(installment, data: dict, billing_type: str | None = None) -> AsaasCharge:
    charge, _ = AsaasCharge.objects.update_or_create(
        asaas_id=data["id"],
        defaults={
            "installment": installment,
            "billing_type": data.get("billingType") or billing_type or "UNDEFINED",
            "status": data.get("status") or "PENDING",
            "value": Decimal(str(data.get("value", installment.amount))),
            "due_date": parse_date(str(data.get("dueDate") or "")) or installment.due_date,
            "invoice_url": data.get("invoiceUrl") or "",
            "bank_slip_url": data.get("bankSlipUrl") or "",
            "last_synced_at": timezone.now(),
        },
    )
    return charge


def cancel_charge(charge: AsaasCharge, api: AsaasClient | None = None):
    if charge.is_paid:
        raise AsaasError("Cobranças já pagas não podem ser canceladas; faça o estorno pelo painel do Asaas.")
    (api or AsaasClient()).delete_payment(charge.asaas_id)
    charge.status = DELETED_STATUS
    charge.last_synced_at = timezone.now()
    charge.save(update_fields=["status", "last_synced_at", "updated_at"])


def _payment_date(data: dict) -> date | None:
    for key in ("paymentDate", "clientPaymentDate", "confirmedDate"):
        if value := parse_date(str(data.get(key) or "")[:10]):
            return value
    return None


@db_transaction.atomic
def apply_payment(charge: AsaasCharge, data: dict):
    """Update the charge from an Asaas payment object and mirror it locally."""
    previous = charge.status
    charge.status = data.get("status") or charge.status
    charge.invoice_url = data.get("invoiceUrl") or charge.invoice_url
    charge.bank_slip_url = data.get("bankSlipUrl") or charge.bank_slip_url
    if data.get("value") is not None:
        charge.value = Decimal(str(data["value"]))
    if due := parse_date(str(data.get("dueDate") or "")):
        charge.due_date = due
    charge.last_synced_at = timezone.now()
    charge.save()

    installment = Installment.objects.select_for_update().get(pk=charge.installment_id)
    if charge.status in PAID_STATUSES and installment.status != Installment.Status.PAID:
        installment.mark_paid(_payment_date(data) or timezone.localdate())
        db_transaction.on_commit(lambda: auto_receipt(installment.pk))
        db_transaction.on_commit(lambda: _notify_payment(installment.pk))
    elif previous in PAID_STATUSES and charge.status not in PAID_STATUSES:
        # Refund / chargeback / "received in cash" undone: money is no longer in.
        if installment.status == Installment.Status.PAID:
            installment.mark_pending()


def _charge_for_payment(data: dict) -> AsaasCharge | None:
    payment_id = data.get("id")
    charge = AsaasCharge.objects.filter(asaas_id=payment_id).first()
    if charge:
        return charge
    # Charge created remotely but never stored (e.g. crash right after the API call).
    ref = str(data.get("externalReference") or "")
    if ref.startswith(EXTERNAL_REF_PREFIX) and ref[len(EXTERNAL_REF_PREFIX):].isdigit():
        installment = Installment.objects.filter(pk=int(ref[len(EXTERNAL_REF_PREFIX):])).first()
        if installment and payment_id:
            return _save_charge(installment, data)
    return None


def process_webhook(payload: dict) -> str:
    """Apply a webhook payload. Returns a short description of what happened."""
    event = payload.get("event", "")
    payment = payload.get("payment")
    if not isinstance(payment, dict):
        return f"evento {event} ignorado (sem cobrança)"
    charge = _charge_for_payment(payment)
    if charge is None:
        return f"cobrança {payment.get('id')} desconhecida; ignorada"
    if event == EVENT_PAYMENT_DELETED:
        payment = {**payment, "status": DELETED_STATUS}
    apply_payment(charge, payment)
    return f"cobrança {charge.asaas_id} -> {charge.status}"


def record_and_process_webhook(payload: dict, event_id: str) -> tuple[WebhookEvent, bool]:
    """Store the event (idempotently) and process it once. Returns (event, was_duplicate)."""
    payment = payload.get("payment") if isinstance(payload.get("payment"), dict) else {}
    event, created = WebhookEvent.objects.get_or_create(
        event_id=event_id,
        defaults={"event": payload.get("event", "")[:60], "payment_id": str(payment.get("id", ""))[:40],
                  "payload": payload},
    )
    if not created and event.processed_at:
        return event, True
    try:
        process_webhook(payload)
    except Exception as exc:  # recorded for inspection; the daily sync is the safety net
        logger.exception("Asaas webhook %s failed", event_id)
        event.error = str(exc)[:2000]
    else:
        event.error = ""
        event.processed_at = timezone.now()
    event.save(update_fields=["error", "processed_at"])
    return event, False


def sync_open_charges(api: AsaasClient | None = None) -> dict:
    """Re-read every open charge from Asaas (safety net for missed webhooks)."""
    api = api or AsaasClient()
    stats = {"checked": 0, "updated": 0, "errors": []}
    for charge in AsaasCharge.objects.exclude(status__in=FINAL_STATUSES).select_related("installment"):
        stats["checked"] += 1
        try:
            data = api.get_payment(charge.asaas_id)
        except AsaasError as exc:
            if exc.status == 404:
                data = {"status": DELETED_STATUS}
            else:
                stats["errors"].append(f"{charge.asaas_id}: {exc}")
                continue
        if data.get("deleted"):
            data = {**data, "status": DELETED_STATUS}
        before = charge.status
        apply_payment(charge, data)
        stats["updated"] += int(charge.status != before)
    return stats


def get_balance(api: AsaasClient | None = None) -> Decimal | None:
    """Account balance, cached for 5 minutes. None when unavailable."""
    cached = cache.get("asaas:balance")
    if cached is not None:
        return cached
    try:
        data = (api or AsaasClient()).get_balance()
    except AsaasError:
        return None
    balance = Decimal(str(data.get("balance", 0)))
    cache.set("asaas:balance", balance, 300)
    return balance


def _notify_payment(installment_id: int):
    from telegram_bot.notify import payment_received

    try:
        payment_received(installment_id)
    except Exception:  # a notification must never break payment processing
        logger.exception("Payment notification failed")


# --- automatic receipts ----------------------------------------------------------

def _payee():
    from receipts.models import Receipt

    name, document, location = settings.RECEIPT_PAYEE_NAME, settings.RECEIPT_PAYEE_DOCUMENT, settings.RECEIPT_LOCATION
    if not (name and document and location):
        last = Receipt.objects.exclude(payee_name="").order_by("-id").first()
        if last:
            name, document = name or last.payee_name, document or last.payee_document
            location = location or last.location
    return name, document, location


def auto_receipt(installment_id: int):
    """Create the PDF receipt for a paid installment, once."""
    if not settings.ASAAS_AUTO_RECEIPT:
        return None
    from receipts.models import Receipt, ReceiptItem
    from receipts.views import _save_pdf

    installment = Installment.objects.select_related("transaction__client").get(pk=installment_id)
    client = installment.transaction.client
    if client is None or Receipt.objects.filter(installment=installment).exists():
        return None
    name, document, location = _payee()
    if not (name and document and location):
        logger.warning("Auto receipt skipped: set RECEIPT_PAYEE_NAME/DOCUMENT/LOCATION or issue one receipt manually.")
        return None
    tx = installment.transaction
    with db_transaction.atomic():
        receipt = Receipt.objects.create(
            installment=installment,
            payer_name=client.name,
            payer_document=client.document_display,
            payee_name=name,
            payee_document=document,
            location=location,
            issue_date=installment.payment_date or timezone.localdate(),
        )
        label = f"{tx.description}" + (f" – parcela {installment.number}/{tx.installments_count}"
                                       if tx.installments_count > 1 else "")
        ReceiptItem.objects.create(receipt=receipt, description=label, price=installment.amount)
        _save_pdf(receipt)
    return receipt
