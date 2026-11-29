from django.contrib import admin

from .models import Client


@admin.register(Client)
class ClientAdmin(admin.ModelAdmin):
    list_display = ["name", "document", "email", "phone", "asaas_customer_id"]
    search_fields = ["name", "document", "email"]
    readonly_fields = ["asaas_customer_id"]
