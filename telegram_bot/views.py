import hmac
import json
import logging

from django.conf import settings
from django.http import HttpResponseBadRequest, HttpResponseForbidden, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .api import TelegramClient, TelegramError
from .handlers import handle_callback, handle_text
from .notify import allowed_chat_ids

logger = logging.getLogger(__name__)
SECRET_HEADER = "HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN"


def _setup_reply(chat_id) -> str:
    return (
        "Bot ainda não liberado.\n"
        f"O ID deste chat é <code>{chat_id}</code>. Adicione-o em TELEGRAM_ALLOWED_CHAT_IDS "
        "nas configurações do servidor para começar a usar."
    )


@csrf_exempt
@require_POST
def webhook(request):
    """Endpoint registered with Telegram's setWebhook (see `manage.py telegram_setup`)."""
    expected = settings.TELEGRAM_WEBHOOK_SECRET
    if not expected or not settings.TELEGRAM_BOT_TOKEN:
        return HttpResponseForbidden("bot not configured")
    if not hmac.compare_digest(request.META.get(SECRET_HEADER, ""), expected):
        return HttpResponseForbidden("invalid secret")
    try:
        update = json.loads(request.body)
    except (ValueError, UnicodeDecodeError):
        return HttpResponseBadRequest("invalid json")

    try:
        process_update(update, TelegramClient())
    except TelegramError as exc:
        logger.warning("Telegram reply failed: %s", exc)
    except Exception:  # a bug in a handler must not make Telegram retry the update forever
        logger.exception("Telegram update %s failed", update.get("update_id"))
    # Always 200: Telegram re-sends updates that don't get one.
    return JsonResponse({"ok": True})


def process_update(update: dict, api: TelegramClient):
    allowed = allowed_chat_ids()

    if message := update.get("message"):
        chat_id = message.get("chat", {}).get("id")
        if chat_id not in allowed:
            if not allowed:  # setup mode: tell the owner which ID to allow
                api.send_message(chat_id, _setup_reply(chat_id))
            else:
                logger.info("Ignoring Telegram message from chat %s (not allowed)", chat_id)
            return
        reply = handle_text(message.get("text", ""))
        api.send_message(chat_id, reply.text, reply_markup=reply.markup, parse_mode=reply.parse_mode)
        return

    if callback := update.get("callback_query"):
        chat_id = (callback.get("message") or {}).get("chat", {}).get("id")
        if chat_id not in allowed:
            api.answer_callback_query(callback["id"])
            return
        reply = handle_callback(callback.get("data", ""))
        api.answer_callback_query(callback["id"])
        api.send_message(chat_id, reply.text, reply_markup=reply.markup, parse_mode=reply.parse_mode)
