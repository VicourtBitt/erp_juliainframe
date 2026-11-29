"""Re-read open Asaas charges (safety net for missed webhooks).

Schedule daily, e.g. on Heroku Scheduler:  python manage.py asaas_sync
"""

from django.core.management.base import BaseCommand, CommandError

from asaas.client import AsaasError, is_configured
from asaas.services import sync_open_charges


class Command(BaseCommand):
    help = "Sincroniza com o Asaas o status das cobranças em aberto."

    def handle(self, *args, **opts):
        if not is_configured():
            self.stdout.write(self.style.WARNING("ASAAS_API_KEY não configurada; nada a fazer."))
            return
        try:
            stats = sync_open_charges()
        except AsaasError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"{stats['checked']} verificada(s), {stats['updated']} atualizada(s).")
        if stats["errors"]:
            raise CommandError("Erros: " + "; ".join(stats["errors"]))
