from django.contrib import admin

from .models import Ad, AdGroup, Campaign, SyncRun


@admin.register(Campaign)
class CampaignAdmin(admin.ModelAdmin):
    list_display = ["name", "platform", "status", "account_id", "currency"]
    list_filter = ["platform", "status"]
    search_fields = ["name", "external_id"]


@admin.register(AdGroup)
class AdGroupAdmin(admin.ModelAdmin):
    list_display = ["name", "campaign", "status"]
    search_fields = ["name", "external_id"]


@admin.register(Ad)
class AdAdmin(admin.ModelAdmin):
    list_display = ["name", "ad_group", "status"]
    search_fields = ["name", "external_id"]


@admin.register(SyncRun)
class SyncRunAdmin(admin.ModelAdmin):
    list_display = ["platform", "status", "date_from", "date_to", "rows", "started_at", "error"]
    list_filter = ["platform", "status"]
