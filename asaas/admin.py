from django.contrib import admin

from .models import AsaasCharge, WebhookEvent


@admin.register(AsaasCharge)
class AsaasChargeAdmin(admin.ModelAdmin):
    list_display = ["asaas_id", "installment", "billing_type", "status", "value", "due_date", "last_synced_at"]
    list_filter = ["status", "billing_type"]
    search_fields = ["asaas_id", "installment__transaction__description"]
    raw_id_fields = ["installment"]


@admin.register(WebhookEvent)
class WebhookEventAdmin(admin.ModelAdmin):
    list_display = ["event_id", "event", "payment_id", "received_at", "processed_at", "error"]
    list_filter = ["event"]
    search_fields = ["event_id", "payment_id"]
    readonly_fields = ["event_id", "event", "payment_id", "payload", "received_at", "processed_at", "error"]
