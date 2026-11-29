import hashlib
import hmac
import json
import logging

from django.conf import settings
from django.contrib import messages
from django.http import HttpResponseBadRequest, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from core.pagination import paginate
from finance.models import Transaction

from . import services
from .client import AsaasClient, AsaasError, is_configured
from .constants import BillingType
from .models import AsaasCharge, WebhookEvent
from .sharing import share_context

logger = logging.getLogger(__name__)
WEBHOOK_TOKEN_HEADER = "HTTP_ASAAS_ACCESS_TOKEN"  # "asaas-access-token"


@csrf_exempt
@require_POST
def webhook(request):
    """Endpoint registered in Asaas (Integrações > Webhooks)."""
    expected = settings.ASAAS_WEBHOOK_TOKEN
    if not expected:
        logger.error("Asaas webhook received but ASAAS_WEBHOOK_TOKEN is not set; refusing.")
        return HttpResponseForbidden("webhook token not configured")
    if not hmac.compare_digest(request.META.get(WEBHOOK_TOKEN_HEADER, ""), expected):
        return HttpResponseForbidden("invalid token")
    try:
        payload = json.loads(request.body)
    except (ValueError, UnicodeDecodeError):
        return HttpResponseBadRequest("invalid json")
    if not isinstance(payload, dict):
        return HttpResponseBadRequest("invalid payload")
    event_id = str(payload.get("id") or "") or "body:" + hashlib.sha256(request.body).hexdigest()
    event, duplicate = services.record_and_process_webhook(payload, event_id[:80])
    # Always 200 once stored: repeated failures make Asaas pause the webhook queue,
    # and errors are recorded on the event and retried by the daily sync.
    return JsonResponse({"received": True, "duplicate": duplicate, "error": bool(event.error)})


def overview(request):
    charges = AsaasCharge.objects.select_related("installment__transaction__client")
    status = request.GET.get("status", "")
    if status == "open":
        charges = charges.exclude(status__in=["RECEIVED", "CONFIRMED", "RECEIVED_IN_CASH", "REFUNDED", "DELETED"])
    elif status:
        charges = charges.filter(status=status)
    return render(
        request,
        "asaas/overview.html",
        {
            "configured": is_configured(),
            "environment": settings.ASAAS_ENVIRONMENT,
            "webhook_ready": bool(settings.ASAAS_WEBHOOK_TOKEN),
            "webhook_url": request.build_absolute_uri(reverse("asaas:webhook")),
            "balance": services.get_balance() if is_configured() else None,
            "charges": paginate(request, charges),
            "events": WebhookEvent.objects.all()[:15],
            "status": status,
        },
    )


@require_POST
def sync(request):
    try:
        stats = services.sync_open_charges()
    except AsaasError as exc:
        messages.error(request, str(exc))
    else:
        msg = f"{stats['checked']} cobrança(s) verificada(s), {stats['updated']} atualizada(s)."
        if stats["errors"]:
            messages.warning(request, msg + " Erros: " + "; ".join(stats["errors"][:5]))
        else:
            messages.success(request, msg)
    return redirect(request.POST.get("next") or "asaas:overview")


@require_POST
def charge_create(request, transaction_pk):
    tx = get_object_or_404(Transaction.objects.select_related("client"), pk=transaction_pk)
    billing_type = request.POST.get("billing_type", BillingType.UNDEFINED)
    if billing_type not in BillingType.values:
        messages.error(request, "Forma de pagamento inválida.")
        return redirect("finance:transaction_detail", pk=tx.pk)
    try:
        result = services.charge_installments(tx, billing_type)
    except AsaasError as exc:
        messages.error(request, str(exc))
    else:
        if result.created:
            messages.success(request, f"{len(result.created)} cobrança(s) gerada(s) no Asaas.")
        if result.errors:
            messages.error(request, "Algumas cobranças falharam: " + "; ".join(result.errors))
        if not result.created and not result.errors:
            messages.info(request, "Nenhuma parcela pendente sem cobrança.")
    return redirect("finance:transaction_detail", pk=tx.pk)


@require_POST
def charge_cancel(request, pk):
    charge = get_object_or_404(AsaasCharge, pk=pk)
    try:
        services.cancel_charge(charge)
    except AsaasError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"Cobrança {charge.asaas_id} cancelada no Asaas.")
    return redirect("finance:transaction_detail", pk=charge.installment.transaction_id)


@require_POST
def charge_refresh(request, pk):
    charge = get_object_or_404(AsaasCharge, pk=pk)
    try:
        services.apply_payment(charge, AsaasClient().get_payment(charge.asaas_id))
    except AsaasError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"Cobrança atualizada: {charge.status_label}.")
    return redirect("finance:transaction_detail", pk=charge.installment.transaction_id)


def charge_payment_info(request, pk):
    """Pix QR code / copia-e-cola and boleto line, fetched on demand."""
    charge = get_object_or_404(AsaasCharge.objects.select_related("installment__transaction__client"), pk=pk)
    pix, boleto, errors = None, None, []
    if charge.is_open:
        api = AsaasClient()
        if charge.billing_type in {BillingType.PIX, BillingType.UNDEFINED}:
            try:
                pix = api.get_pix_qr_code(charge.asaas_id)
            except AsaasError as exc:
                errors.append(f"Pix: {exc}")
        if charge.billing_type in {BillingType.BOLETO, BillingType.UNDEFINED}:
            try:
                boleto = api.get_identification_field(charge.asaas_id)
            except AsaasError as exc:
                errors.append(f"Boleto: {exc}")
    share = share_context(charge.installment.transaction, [charge]) if charge.is_open and charge.invoice_url else None
    return render(request, "asaas/payment_info.html",
                  {"charge": charge, "pix": pix, "boleto": boleto, "errors": errors, "share": share})

