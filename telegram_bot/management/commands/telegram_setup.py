"""Register the bot's webhook and command menu with Telegram.

    python manage.py telegram_setup https://<your-app>/telegram/webhook/
    python manage.py telegram_setup --info      # show current webhook status
    python manage.py telegram_setup --delete    # unregister the webhook
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from telegram_bot.api import TelegramClient, TelegramError
from telegram_bot.handlers import COMMANDS


class Command(BaseCommand):
    help = "Registra o webhook e o menu de comandos do bot no Telegram."

    def add_arguments(self, parser):
        parser.add_argument("url", nargs="?", help="URL pública do webhook (termina em /telegram/webhook/).")
        parser.add_argument("--info", action="store_true")
        parser.add_argument("--delete", action="store_true")

    def handle(self, *args, url=None, info=False, delete=False, **opts):
        try:
            api = TelegramClient()
            if info:
                data = api.get_webhook_info()
                for key in ("url", "pending_update_count", "last_error_date", "last_error_message"):
                    self.stdout.write(f"{key}: {data.get(key, '')}")
                return
            if delete:
                api.delete_webhook()
                self.stdout.write(self.style.SUCCESS("Webhook removido."))
                return
            if not url or not url.startswith("https://"):
                raise CommandError("Informe a URL https do webhook, ex.: https://meuapp.herokuapp.com/telegram/webhook/")
            if not settings.TELEGRAM_WEBHOOK_SECRET:
                raise CommandError("Defina TELEGRAM_WEBHOOK_SECRET antes de registrar o webhook.")
            api.set_webhook(url, settings.TELEGRAM_WEBHOOK_SECRET)
            api.set_my_commands(COMMANDS)
        except TelegramError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(f"Webhook registrado em {url} e menu de comandos atualizado."))
        if not settings.TELEGRAM_ALLOWED_CHAT_IDS:
            self.stdout.write("Agora mande /start ao bot: ele responde com o ID do chat para TELEGRAM_ALLOWED_CHAT_IDS.")
