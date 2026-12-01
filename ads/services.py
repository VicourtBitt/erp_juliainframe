"""Import ad metrics and build the reports shown on the dashboard and in Telegram."""

import logging
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from . import google_ads, meta
from .models import Ad, AdDailyMetric, AdGroup, Campaign, CampaignDailyMetric, Platform, SyncRun
from .rows import AdsAPIError, MetricRow

logger = logging.getLogger(__name__)
ZERO = Decimal("0")

PLATFORMS = {
    Platform.META: meta,
    Platform.GOOGLE: google_ads,
}


def configured_platforms() -> list[str]:
    return [p for p, module in PLATFORMS.items() if module.is_configured()]


# --- import -------------------------------------------------------------------

@transaction.atomic
def store_rows(platform: str, rows: list[MetricRow], date_from: date, date_to: date, accounts=None) -> int:
    """Replace the platform's metrics in [date_from, date_to] with ``rows``.

    Re-importing a window (the default is the last 7 days) picks up the
    platforms' late corrections and attributions; replacing instead of
    adding keeps re-runs idempotent.
    """
    # Clear every synced account, including those that returned no rows (no spend in the window).
    accounts = set(accounts or ()) | {r.account_id for r in rows}
    CampaignDailyMetric.objects.filter(
        campaign__platform=platform, campaign__account_id__in=accounts, date__range=(date_from, date_to)
    ).delete()
    AdDailyMetric.objects.filter(
        ad__ad_group__campaign__platform=platform, ad__ad_group__campaign__account_id__in=accounts,
        date__range=(date_from, date_to),
    ).delete()

    campaigns, groups, ads = {}, {}, {}

    def campaign_for(r: MetricRow) -> Campaign:
        if r.campaign_id not in campaigns:
            obj, _ = Campaign.objects.update_or_create(
                platform=platform, external_id=r.campaign_id,
                defaults={"name": r.campaign_name[:255], "status": r.campaign_status, "currency": r.currency,
                          "account_id": r.account_id},
            )
            campaigns[r.campaign_id] = obj
        return campaigns[r.campaign_id]

    campaign_metrics, ad_metrics = [], []
    for r in rows:
        campaign = campaign_for(r)
        values = {"date": r.date, "impressions": r.impressions, "clicks": r.clicks, "spend": r.spend,
                  "results": r.results}
        if r.level == "campaign":
            campaign_metrics.append(CampaignDailyMetric(campaign=campaign, **values))
            continue
        key = (campaign.pk, r.ad_group_id)
        if key not in groups:
            groups[key], _ = AdGroup.objects.update_or_create(
                campaign=campaign, external_id=r.ad_group_id,
                defaults={"name": (r.ad_group_name or r.ad_group_id)[:255], "status": r.ad_group_status},
            )
        group = groups[key]
        akey = (group.pk, r.ad_id)
        if akey not in ads:
            ads[akey], _ = Ad.objects.update_or_create(
                ad_group=group, external_id=r.ad_id,
                defaults={"name": (r.ad_name or r.ad_id)[:255], "status": r.ad_status},
            )
        ad_metrics.append(AdDailyMetric(ad=ads[akey], **values))

    CampaignDailyMetric.objects.bulk_create(campaign_metrics)
    AdDailyMetric.objects.bulk_create(ad_metrics)
    return len(rows)


def sync_platform(platform: str, days: int = 7, today: date | None = None, client=None) -> SyncRun:
    """Import the last ``days`` days (including today) for one platform. Never raises."""
    today = today or timezone.localdate()
    date_from, date_to = today - timedelta(days=days - 1), today
    run = SyncRun.objects.create(platform=platform, date_from=date_from, date_to=date_to)
    try:
        module = PLATFORMS[platform]
        rows = module.fetch_rows(date_from, date_to, client=client)
        run.rows = store_rows(platform, rows, date_from, date_to, accounts=module.configured_accounts())
        run.status = SyncRun.Status.OK
    except AdsAPIError as exc:
        run.status, run.error = SyncRun.Status.FAILED, str(exc)[:2000]
    except Exception as exc:  # unexpected payloads: record instead of crashing the scheduler
        logger.exception("Ads sync %s failed", platform)
        run.status, run.error = SyncRun.Status.FAILED, f"Erro inesperado: {exc}"[:2000]
    run.finished_at = timezone.now()
    run.save()
    return run


def sync_all(days: int = 7) -> list[SyncRun]:
    return [sync_platform(p, days=days) for p in configured_platforms()]


def last_runs() -> dict:
    return {p: SyncRun.objects.filter(platform=p).first() for p in Platform.values}


# --- reports -------------------------------------------------------------------

def _ratios(row: dict) -> dict:
    impressions, clicks, spend, results = (row.get("impressions") or 0, row.get("clicks") or 0,
                                           row.get("spend") or ZERO, row.get("results") or ZERO)
    return {
        **row,
        "impressions": impressions, "clicks": clicks, "spend": spend, "results": results,
        "ctr": (Decimal(clicks) / impressions * 100) if impressions else None,
        "cpc": (spend / clicks) if clicks else None,
        "cpr": (spend / results) if results else None,
    }


SUMS = {"impressions": Sum("impressions"), "clicks": Sum("clicks"), "spend": Sum("spend"), "results": Sum("results")}


def _campaign_metrics(date_from, date_to, platform=None):
    qs = CampaignDailyMetric.objects.filter(date__range=(date_from, date_to))
    return qs.filter(campaign__platform=platform) if platform else qs


def summary(date_from: date, date_to: date, platform: str | None = None) -> dict:
    qs = _campaign_metrics(date_from, date_to, platform)
    totals = _ratios(qs.aggregate(**SUMS))
    by_day = {r["date"]: r for r in qs.values("date").annotate(**SUMS)}
    days, cursor = [], date_from
    while cursor <= date_to:
        days.append(cursor)
        cursor += timedelta(days=1)
    chart = {
        "labels": [d.strftime("%d/%m") for d in days],
        "spend": [float(by_day.get(d, {}).get("spend") or 0) for d in days],
        "clicks": [int(by_day.get(d, {}).get("clicks") or 0) for d in days],
        "results": [float(by_day.get(d, {}).get("results") or 0) for d in days],
    }
    by_platform = {
        r["campaign__platform"]: _ratios(r)
        for r in qs.values("campaign__platform").annotate(**SUMS)
    }
    campaigns = [
        _ratios({**r, "name": r["campaign__name"], "status": r["campaign__status"],
                 "platform": r["campaign__platform"], "campaign_pk": r["campaign_id"], "subtitle": ""})
        for r in qs.values(
            "campaign_id", "campaign__name", "campaign__platform", "campaign__status", "campaign__currency"
        ).annotate(**SUMS).order_by("-spend")
    ]
    currencies = {c["campaign__currency"] for c in campaigns}
    return {"totals": totals, "chart": chart, "by_platform": by_platform, "campaigns": campaigns,
            "mixed_currencies": len(currencies) > 1}


def campaign_detail(campaign: Campaign, date_from: date, date_to: date) -> dict:
    ad_qs = AdDailyMetric.objects.filter(ad__ad_group__campaign=campaign, date__range=(date_from, date_to))
    groups = [_ratios({**r, "name": r["ad__ad_group__name"], "status": r["ad__ad_group__status"], "subtitle": ""})
              for r in ad_qs.values("ad__ad_group_id", "ad__ad_group__name", "ad__ad_group__status")
              .annotate(**SUMS).order_by("-spend")]
    ads = [_ratios({**r, "name": r["ad__name"], "status": r["ad__status"], "subtitle": r["ad__ad_group__name"]})
           for r in ad_qs.values("ad_id", "ad__name", "ad__status", "ad__ad_group__name")
           .annotate(**SUMS).order_by("-spend")]
    totals = _ratios(campaign.daily_metrics.filter(date__range=(date_from, date_to)).aggregate(**SUMS))
    covered = ad_qs.aggregate(v=Sum("spend"))["v"] or ZERO
    return {"totals": totals, "groups": groups, "ads": ads,
            # e.g. Google Performance Max: spend with no ad-level breakdown
            "unattributed_spend": max(totals["spend"] - covered, ZERO)}


def top_campaigns(date_from: date, date_to: date, limit: int = 3) -> list[dict]:
    return summary(date_from, date_to)["campaigns"][:limit]


def per_platform_totals(date_from: date, date_to: date) -> dict:
    data = defaultdict(lambda: _ratios({}))
    data.update(summary(date_from, date_to)["by_platform"])
    return data
