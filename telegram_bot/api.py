"""Minimal client for the Telegram Bot API (https://core.telegram.org/bots/api)."""

import logging

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

API_BASE = "https://api.telegram.org"
MAX_MESSAGE_LENGTH = 4096


class TelegramError(Exception):
    pass


def is_configured() -> bool:
    return bool(settings.TELEGRAM_BOT_TOKEN)


class TelegramClient:
    def __init__(self, token=None, session=None, timeout=15):
        self.token = token if token is not None else settings.TELEGRAM_BOT_TOKEN
        if not self.token:
            raise TelegramError("TELEGRAM_BOT_TOKEN não configurado.")
        self.session = session or requests.Session()
        self.timeout = timeout

    def call(self, method: str, **params):
        payload = {k: v for k, v in params.items() if v is not None}
        try:
            response = self.session.post(f"{API_BASE}/bot{self.token}/{method}", json=payload, timeout=self.timeout)
            data = response.json()
        except (requests.RequestException, ValueError) as exc:
            # Never log the URL: it contains the bot token.
            logger.warning("Telegram %s failed: %s", method, type(exc).__name__)
            raise TelegramError(f"Falha de comunicação com o Telegram ({type(exc).__name__}).") from exc
        if not data.get("ok"):
            raise TelegramError(f"Telegram recusou {method}: {data.get('description', 'erro desconhecido')}")
        return data.get("result")

    def send_message(self, chat_id, text, reply_markup=None, parse_mode="HTML"):
        if len(text) > MAX_MESSAGE_LENGTH:
            text = text[: MAX_MESSAGE_LENGTH - 20] + "\n…(mensagem cortada)"
        return self.call(
            "sendMessage", chat_id=chat_id, text=text, parse_mode=parse_mode, reply_markup=reply_markup,
            link_preview_options={"is_disabled": True},
        )

    def edit_message_text(self, chat_id, message_id, text, reply_markup=None, parse_mode="HTML"):
        return self.call("editMessageText", chat_id=chat_id, message_id=message_id, text=text,
                         parse_mode=parse_mode, reply_markup=reply_markup,
                         link_preview_options={"is_disabled": True})

    def answer_callback_query(self, callback_query_id, text=None):
        return self.call("answerCallbackQuery", callback_query_id=callback_query_id, text=text)

    def set_webhook(self, url, secret_token):
        return self.call("setWebhook", url=url, secret_token=secret_token,
                         allowed_updates=["message", "callback_query"], drop_pending_updates=True)

    def delete_webhook(self):
        return self.call("deleteWebhook")

    def get_webhook_info(self):
        return self.call("getWebhookInfo")

    def set_my_commands(self, commands):
        return self.call("setMyCommands", commands=[{"command": c, "description": d} for c, d in commands])


def keyboard(rows):
    """Inline keyboard from rows of (label, callback_data)."""
    return {"inline_keyboard": [[{"text": label, "callback_data": data} for label, data in row] for row in rows]}
