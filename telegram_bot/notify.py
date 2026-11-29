"""Sending messages to the allowed chats (notifications, digest)."""

import logging

from django.conf import settings

from .api import TelegramClient, TelegramError, is_configured

logger = logging.getLogger(__name__)


def allowed_chat_ids() -> set[int]:
    return set(settings.TELEGRAM_ALLOWED_CHAT_IDS)


def broadcast(text: str, api: TelegramClient | None = None) -> int:
    """Send to every allowed chat. Never raises: notifications must not break the caller."""
    if not is_configured() or not allowed_chat_ids():
        return 0
    try:
        api = api or TelegramClient()
    except TelegramError:
        return 0
    sent = 0
    for chat_id in allowed_chat_ids():
        try:
            api.send_message(chat_id, text)
            sent += 1
        except TelegramError as exc:
            logger.warning("Telegram notification to %s failed: %s", chat_id, exc)
    return sent


def payment_received(installment_id: int):
    """Called by the Asaas integration after a payment is confirmed."""
    from finance.models import Installment

    from .handlers import payment_received_text

    inst = Installment.objects.select_related("transaction__client").filter(pk=installment_id).first()
    if inst is not None:
        broadcast(payment_received_text(inst))
