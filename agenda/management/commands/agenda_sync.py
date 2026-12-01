"""Push to Google Calendar every appointment that failed to sync or changed since its last sync."""

from django.core.management.base import BaseCommand, CommandError

from agenda import google_calendar as gcal
from agenda.models import Appointment


class Command(BaseCommand):
    help = "Reenvia ao Google Calendar os compromissos não sincronizados."

    def handle(self, *args, **opts):
        if not gcal.is_configured():
            self.stdout.write(self.style.WARNING("Google Calendar não configurado; nada a fazer."))
            return
        client = gcal.CalendarClient()
        pending = [a for a in Appointment.objects.select_related("client", "transaction") if a.needs_sync]
        failures = [a for a in pending if not gcal.sync_appointment(a, client)]
        self.stdout.write(f"{len(pending) - len(failures)} de {len(pending)} compromisso(s) sincronizado(s).")
        if failures:
            raise CommandError("Falharam: " + "; ".join(f"{a.pk}: {a.google_sync_error}" for a in failures[:5]))
