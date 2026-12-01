from datetime import datetime, time, timedelta

from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from django.utils import timezone


class Appointment(models.Model):
    """A scheduled appointment (shoot, event, meeting...), mirrored to Google Calendar.

    It can optionally be linked to a client and/or a sale. The system is the
    source of truth: changes are pushed to Google, not read back.
    """

    class Kind(models.TextChoices):
        SESSION = "session", "Ensaio"
        EVENT = "event", "Evento"
        MEETING = "meeting", "Reunião"
        DELIVERY = "delivery", "Entrega"
        OTHER = "other", "Outro"

    title = models.CharField("título", max_length=200)
    kind = models.CharField("tipo", max_length=10, choices=Kind.choices, default=Kind.MEETING)
    all_day = models.BooleanField("dia inteiro", default=False)
    start = models.DateTimeField("início")
    end = models.DateTimeField("fim")
    location = models.CharField("local", max_length=255, blank=True)
    description = models.TextField("descrição", blank=True)
    client = models.ForeignKey(
        "clients.Client", verbose_name="cliente", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="appointments",
    )
    transaction = models.ForeignKey(
        "finance.Transaction", verbose_name="venda", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="appointments",
    )
    google_event_id = models.CharField("ID no Google Calendar", max_length=1024, blank=True, editable=False)
    google_synced_at = models.DateTimeField(null=True, blank=True, editable=False)
    google_sync_error = models.TextField(blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "compromisso"
        ordering = ["start", "id"]

    def __str__(self):
        return f"{self.title} ({timezone.localtime(self.start):%d/%m/%Y %H:%M})"

    def get_absolute_url(self):
        return reverse("agenda:edit", args=[self.pk])

    def clean(self):
        if self.start and self.end and self.end < self.start:
            raise ValidationError({"end": "O fim deve ser depois do início."})

    @classmethod
    def all_day_bounds(cls, first_day, last_day):
        """Aware datetimes spanning whole local days, from first_day 00:00 to last_day 23:59:59."""
        tz = timezone.get_current_timezone()
        return (timezone.make_aware(datetime.combine(first_day, time.min), tz),
                timezone.make_aware(datetime.combine(last_day, time(23, 59, 59)), tz))

    @property
    def local_start(self):
        return timezone.localtime(self.start)

    @property
    def local_end(self):
        return timezone.localtime(self.end)

    @property
    def needs_sync(self):
        return not self.google_synced_at or self.google_synced_at < self.updated_at - timedelta(seconds=1)

    @property
    def when_display(self) -> str:
        start, end = self.local_start, self.local_end
        if self.all_day:
            if start.date() == end.date():
                return f"{start:%d/%m/%Y} (dia inteiro)"
            return f"{start:%d/%m/%Y} a {end:%d/%m/%Y} (dia inteiro)"
        if start.date() == end.date():
            return f"{start:%d/%m/%Y}, {start:%H:%M}–{end:%H:%M}"
        return f"{start:%d/%m/%Y %H:%M} a {end:%d/%m/%Y %H:%M}"
