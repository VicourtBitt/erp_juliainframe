"""Messages and share URLs for sending Asaas charge links to a client.

Nothing is sent by the server: the app builds a WhatsApp (wa.me) link, a
mailto: link and plain text to copy, and the user sends them from their
own WhatsApp / e-mail.
"""

from urllib.parse import quote, urlencode

from core.templatetags.brl import format_brl
from clients.models import only_digits

from .constants import BillingType

METHOD_PHRASES = {
    BillingType.UNDEFINED: "Pix, boleto ou cartão",
    BillingType.PIX: "Pix",
    BillingType.BOLETO: "boleto",
    BillingType.CREDIT_CARD: "cartão de crédito",
}


def shareable_charges(transaction):
    """Open charges of a sale that have an invoice link, in installment order."""
    from .models import AsaasCharge

    return [
        c for c in AsaasCharge.objects.filter(installment__transaction=transaction)
        .select_related("installment").order_by("installment__number", "-created_at")
        if c.is_open and c.invoice_url
    ]


def _first_name(client):
    return (client.name.split() or [""])[0] if client else ""


def _line(charge):
    inst = charge.installment
    total = inst.transaction.installments_count
    label = f"Parcela {inst.number}/{total}" if total > 1 else "Pagamento"
    method = METHOD_PHRASES.get(charge.billing_type, charge.billing_type)
    return (f"• {label} – {format_brl(charge.value)} – vence em {charge.due_date:%d/%m/%Y} ({method}):\n"
            f"{charge.invoice_url}")


def payment_message(transaction, charges) -> str:
    """The text sent to the client, listing one link per open installment."""
    name = _first_name(transaction.client)
    greeting = f"Olá, {name}!" if name else "Olá!"
    plural = len(charges) > 1
    intro = (f"Seguem os links para pagamento de \"{transaction.description}\":" if plural
             else f"Segue o link para pagamento de \"{transaction.description}\":")
    lines = "\n\n".join(_line(c) for c in charges)
    return f"{greeting}\n\n{intro}\n\n{lines}\n\nQualquer dúvida, estou à disposição."


def whatsapp_phone(phone: str) -> str:
    """Digits in international format for wa.me; Brazilian numbers get the 55 prefix."""
    digits = only_digits(phone).lstrip("0")
    if len(digits) in (10, 11):  # DDD + number, no country code
        digits = "55" + digits
    return digits if len(digits) >= 12 else ""


def whatsapp_url(phone: str, text: str) -> str:
    # Without a usable number, WhatsApp opens and lets the user pick the contact.
    return f"https://wa.me/{whatsapp_phone(phone)}?{urlencode({'text': text}, quote_via=quote)}"


def mailto_url(email: str, subject: str, body: str) -> str:
    return f"mailto:{quote(email or '')}?{urlencode({'subject': subject, 'body': body}, quote_via=quote)}"


def share_context(transaction, charges) -> dict | None:
    """Everything the templates need to render the send buttons (None when nothing to send)."""
    if not charges:
        return None
    client = transaction.client
    text = payment_message(transaction, charges)
    subject = f"Pagamento – {transaction.description}"
    return {
        "text": text,
        "whatsapp_url": whatsapp_url(client.phone if client else "", text),
        "has_phone": bool(client and whatsapp_phone(client.phone)),
        "mailto_url": mailto_url(client.email if client else "", subject, text),
        "has_email": bool(client and client.email),
        "count": len(charges),
    }
