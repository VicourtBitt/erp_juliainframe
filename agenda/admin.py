from django.contrib import admin

from .models import Appointment


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ["title", "kind", "start", "end", "client", "google_synced_at", "google_sync_error"]
    list_filter = ["kind"]
    search_fields = ["title", "location", "client__name"]
    readonly_fields = ["google_event_id", "google_synced_at", "google_sync_error"]
