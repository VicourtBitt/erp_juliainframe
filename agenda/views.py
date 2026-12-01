import calendar
from datetime import date, datetime, timedelta

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from asaas.sharing import mailto_url, whatsapp_phone, whatsapp_url

from . import google_calendar as gcal
from .forms import AppointmentForm
from .models import Appointment

WEEKDAYS = ["Dom", "Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"]
MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
          "outubro", "novembro", "dezembro"]


def _month_from_request(request) -> date:
    try:
        year, month = (int(x) for x in request.GET.get("mes", "").split("-"))
        return date(year, month, 1)
    except (ValueError, TypeError):
        return timezone.localdate().replace(day=1)


def month_view(request):
    first = _month_from_request(request)
    cal = calendar.Calendar(firstweekday=6)  # weeks start on Sunday
    weeks = cal.monthdatescalendar(first.year, first.month)
    range_start, range_end = Appointment.all_day_bounds(weeks[0][0], weeks[-1][-1])
    items = list(
        Appointment.objects.filter(start__lte=range_end, end__gte=range_start).select_related("client")
    )
    by_day = {}
    for appt in items:
        day, last = appt.local_start.date(), appt.local_end.date()
        while day <= last:
            by_day.setdefault(day, []).append(appt)
            day += timedelta(days=1)
    today = timezone.localdate()
    grid = [[{"date": d, "in_month": d.month == first.month, "today": d == today,
              "items": by_day.get(d, [])} for d in week] for week in weeks]
    prev_month = (first - timedelta(days=1)).replace(day=1)
    next_month = (first + timedelta(days=32)).replace(day=1)
    upcoming = Appointment.objects.filter(end__gte=timezone.now()).select_related("client")[:8]
    return render(request, "agenda/month.html", {
        "grid": grid, "weekdays": WEEKDAYS, "month_label": f"{MONTHS[first.month - 1].capitalize()} de {first.year}",
        "prev": f"{prev_month:%Y-%m}", "next": f"{next_month:%Y-%m}", "upcoming": upcoming,
        "google_configured": gcal.is_configured(),
        "pending_sync": Appointment.objects.exclude(google_sync_error="").count() if gcal.is_configured() else 0,
    })


def _initial_from_query(request) -> dict:
    initial = {}
    tz = timezone.get_current_timezone()
    if day := request.GET.get("data"):
        try:
            d = date.fromisoformat(day)
            initial["start"] = timezone.make_aware(datetime.combine(d, datetime.min.time()).replace(hour=9), tz)
            initial["end"] = initial["start"] + timedelta(hours=1)
        except ValueError:
            pass
    for key, field in (("cliente", "client"), ("venda", "transaction")):
        if (value := request.GET.get(key, "")).isdigit():
            initial[field] = int(value)
    return initial


def _after_save(request, appointment, created: bool):
    verb = "criado" if created else "atualizado"
    if not gcal.is_configured():
        messages.success(request, f"Compromisso {verb}.")
    elif gcal.sync_appointment(appointment):
        messages.success(request, f"Compromisso {verb} e enviado ao Google Calendar.")
    else:
        messages.warning(request, f"Compromisso {verb}, mas não foi possível enviá-lo ao Google Calendar: "
                                  f"{appointment.google_sync_error}")


def appointment_form(request, pk=None):
    obj = get_object_or_404(Appointment, pk=pk) if pk else None
    form = AppointmentForm(request.POST or None, instance=obj, initial=None if obj else _initial_from_query(request))
    if request.method == "POST" and form.is_valid():
        appointment = form.save()
        _after_save(request, appointment, created=obj is None)
        return redirect(appointment)
    share = _share(obj) if obj else None
    return render(request, "agenda/form.html", {
        "form": form, "appointment": obj, "share": share, "google_configured": gcal.is_configured(),
    })


@require_POST
def appointment_sync(request, pk):
    appointment = get_object_or_404(Appointment, pk=pk)
    if gcal.sync_appointment(appointment):
        messages.success(request, "Compromisso enviado ao Google Calendar.")
    else:
        messages.error(request, appointment.google_sync_error or "Google Calendar não configurado.")
    return redirect(appointment)


def appointment_delete(request, pk):
    appointment = get_object_or_404(Appointment, pk=pk)
    error = None
    if request.method == "POST":
        local_only = request.POST.get("local_only") == "1"
        if appointment.google_event_id and gcal.is_configured() and not local_only:
            try:
                gcal.CalendarClient().delete(appointment.google_event_id)
            except gcal.CalendarError as exc:
                error = str(exc)
        if error is None:
            in_google = bool(appointment.google_event_id) and gcal.is_configured() and not local_only
            appointment.delete()
            messages.success(request, "Compromisso apagado também no Google Calendar." if in_google
                             else "Compromisso apagado.")
            return redirect("agenda:month")
    return render(request, "agenda/confirm_delete.html", {"appointment": appointment, "error": error})


def _share(appointment) -> dict:
    """Message for the client with an "add to Google Calendar" link (no Google invite on personal accounts)."""
    client = appointment.client
    greeting = f"Olá, {client.name.split()[0]}!" if client and client.name.split() else "Olá!"
    lines = [greeting, "", f"Confirmando nosso compromisso: {appointment.title}", f"📅 {appointment.when_display}"]
    if appointment.location:
        lines.append(f"📍 {appointment.location}")
    lines += ["", "Adicione à sua agenda:", gcal.add_to_calendar_url(appointment), "", "Qualquer dúvida, estou à disposição."]
    text = "\n".join(lines)
    return {
        "text": text,
        "whatsapp_url": whatsapp_url(client.phone if client else "", text),
        "has_phone": bool(client and whatsapp_phone(client.phone)),
        "mailto_url": mailto_url(client.email if client else "", f"Compromisso – {appointment.title}", text),
        "has_email": bool(client and client.email),
        "count": 1,
    }


def upcoming_for(**filters):
    """Next appointments for a client or sale (used by their pages)."""
    return Appointment.objects.filter(end__gte=timezone.now(), **filters)[:5]


def new_url(**params) -> str:
    from urllib.parse import urlencode

    return reverse("agenda:create") + ("?" + urlencode(params) if params else "")
