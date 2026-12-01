from datetime import date, timedelta

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.background import run_in_background

from . import services
from .models import Campaign, Platform, SyncRun

PRESETS = {"7": 7, "30": 30, "90": 90}
PRESET_LABELS = [("7", "7 dias"), ("30", "30 dias"), ("90", "90 dias")]


def _period(request) -> tuple[date, date, str]:
    today = timezone.localdate()
    try:
        start = date.fromisoformat(request.GET["de"])
        end = date.fromisoformat(request.GET["ate"])
        if start <= end:
            return start, end, "custom"
    except (KeyError, ValueError):
        pass
    preset = request.GET.get("periodo", "30")
    days = PRESETS.get(preset, 30)
    return today - timedelta(days=days - 1), today, preset if preset in PRESETS else "30"


def dashboard(request):
    date_from, date_to, preset = _period(request)
    platform = request.GET.get("plataforma", "")
    if platform not in Platform.values:
        platform = ""
    data = services.summary(date_from, date_to, platform or None)
    return render(request, "ads/dashboard.html", {
        **data, "date_from": date_from, "date_to": date_to, "preset": preset, "platform": platform,
        "platforms": Platform.choices, "configured": services.configured_platforms(), "presets": PRESET_LABELS,
        "runs": services.last_runs(), "running": SyncRun.objects.filter(status=SyncRun.Status.RUNNING).exists(),
    })


def campaign_detail(request, pk):
    campaign = get_object_or_404(Campaign, pk=pk)
    date_from, date_to, preset = _period(request)
    return render(request, "ads/campaign.html", {
        "campaign": campaign, "date_from": date_from, "date_to": date_to, "preset": preset, "presets": PRESET_LABELS,
        **services.campaign_detail(campaign, date_from, date_to),
        "chart": _campaign_chart(campaign, date_from, date_to),
    })


def _campaign_chart(campaign, date_from, date_to):
    by_day = {m.date: m for m in campaign.daily_metrics.filter(date__range=(date_from, date_to))}
    days = [date_from + timedelta(days=i) for i in range((date_to - date_from).days + 1)]
    return {"labels": [d.strftime("%d/%m") for d in days],
            "spend": [float(by_day[d].spend) if d in by_day else 0 for d in days],
            "clicks": [by_day[d].clicks if d in by_day else 0 for d in days],
            "results": [float(by_day[d].results) if d in by_day else 0 for d in days]}


@require_POST
def sync_now(request):
    if not services.configured_platforms():
        messages.error(request, "Nenhuma plataforma de anúncios configurada.")
    elif SyncRun.objects.filter(status=SyncRun.Status.RUNNING, started_at__gte=timezone.now() - timedelta(minutes=10)).exists():
        messages.info(request, "Já existe uma sincronização em andamento.")
    else:
        run_in_background(services.sync_all, 30)
        messages.success(request, "Sincronização iniciada (últimos 30 dias). Atualize a página em alguns instantes.")
    return redirect(request.POST.get("next") or "ads:dashboard")
