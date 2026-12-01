"""Import ad metrics from Meta and Google Ads.

Schedule daily on Heroku Scheduler:  python manage.py ads_sync
Re-imports the last N days (default 7) so late corrections and conversions are picked up.
"""

from django.core.management.base import BaseCommand, CommandError

from ads import services
from ads.models import Platform, SyncRun


class Command(BaseCommand):
    help = "Importa campanhas, conjuntos e anúncios da Meta e do Google Ads."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=7, help="Dias a reimportar, incluindo hoje (padrão: 7).")
        parser.add_argument("--platform", choices=Platform.values, help="Só uma plataforma.")

    def handle(self, *args, days=7, platform=None, **opts):
        platforms = [platform] if platform else services.configured_platforms()
        if not platforms:
            self.stdout.write(self.style.WARNING("Nenhuma plataforma de anúncios configurada; nada a fazer."))
            return
        failed = []
        for p in platforms:
            run = services.sync_platform(p, days=days)
            label = dict(Platform.choices)[p]
            if run.status == SyncRun.Status.OK:
                self.stdout.write(f"{label}: {run.rows} linha(s) de {run.date_from:%d/%m} a {run.date_to:%d/%m}.")
            else:
                failed.append(f"{label}: {run.error}")
        if failed:
            raise CommandError(" | ".join(failed))
