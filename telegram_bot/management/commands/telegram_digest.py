"""Morning digest (overdue and due today) to the allowed chats.

Schedule daily on Heroku Scheduler:  python manage.py telegram_digest
"""

from django.core.management.base import BaseCommand

from telegram_bot.api import is_configured
from telegram_bot.handlers import digest_text
from telegram_bot.notify import allowed_chat_ids, broadcast


class Command(BaseCommand):
    help = "Envia o resumo diário (vencidas e vencendo hoje) pelo Telegram."

    def add_arguments(self, parser):
        parser.add_argument("--always", action="store_true", help="Envia mesmo quando não há nada pendente.")

    def handle(self, *args, always=False, **opts):
        if not is_configured() or not allowed_chat_ids():
            self.stdout.write(self.style.WARNING("Telegram não configurado; nada enviado."))
            return
        text = digest_text()
        if text is None:
            if not always:
                self.stdout.write("Nada vencido nem vencendo hoje; nenhuma mensagem enviada.")
                return
            text = "☀️ Bom dia! Nada vencido e nada vencendo hoje. ✅"
        self.stdout.write(f"Resumo enviado para {broadcast(text)} chat(s).")
