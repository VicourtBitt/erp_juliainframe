"""One-way sync of appointments to Google Calendar (system → Google).

Authentication uses a Google Cloud **service account**: share your calendar
with the service account's e-mail ("Make changes to events") and set
GOOGLE_SERVICE_ACCOUNT_JSON and GOOGLE_CALENDAR_ID. No user login or token
refresh is involved. On a personal Gmail account a service account can't
invite guests, so events carry no attendees.
"""

import base64
import json
import logging
from datetime import timedelta
from datetime import timezone as dt_timezone
from urllib.parse import quote, urlencode

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/calendar.events"]
API_BASE = "https://www.googleapis.com/calendar/v3"


class CalendarError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


GONE = {404, 410}


def is_configured() -> bool:
    return bool(settings.GOOGLE_SERVICE_ACCOUNT_JSON and settings.GOOGLE_CALENDAR_ID)


def _service_account_info() -> dict:
    raw = settings.GOOGLE_SERVICE_ACCOUNT_JSON.strip()
    if not raw.startswith("{"):  # also accept the JSON base64-encoded (handy for some hosts)
        try:
            raw = base64.b64decode(raw).decode("utf-8")
        except (ValueError, UnicodeDecodeError) as exc:
            raise CalendarError("GOOGLE_SERVICE_ACCOUNT_JSON não é um JSON válido.") from exc
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise CalendarError("GOOGLE_SERVICE_ACCOUNT_JSON não é um JSON válido.") from exc


def service_account_email() -> str:
    try:
        return _service_account_info().get("client_email", "")
    except CalendarError:
        return ""


def event_body(appointment) -> dict:
    """Google Calendar event resource for an appointment."""
    tz = settings.TIME_ZONE
    if appointment.all_day:
        # All-day events use dates; Google's end date is exclusive.
        start = {"date": appointment.local_start.date().isoformat()}
        end = {"date": (appointment.local_end.date() + timedelta(days=1)).isoformat()}
    else:
        start = {"dateTime": appointment.local_start.isoformat(), "timeZone": tz}
        end = {"dateTime": appointment.local_end.isoformat(), "timeZone": tz}
    lines = [f"Tipo: {appointment.get_kind_display()}"]
    if appointment.client_id:
        client = appointment.client
        contact = " · ".join(filter(None, [client.phone, client.email]))
        lines.append(f"Cliente: {client.name}" + (f" ({contact})" if contact else ""))
    if appointment.transaction_id:
        lines.append(f"Venda: {appointment.transaction.description}")
    if appointment.description:
        lines += ["", appointment.description]
    return {
        "summary": appointment.title,
        "location": appointment.location,
        "description": "\n".join(lines),
        "start": start,
        "end": end,
        "extendedProperties": {"private": {"jucontract_appointment_id": str(appointment.pk)}},
    }


class CalendarClient:
    def __init__(self, session=None, calendar_id=None, timeout=10):
        self.calendar_id = calendar_id or settings.GOOGLE_CALENDAR_ID
        self.timeout = timeout
        if session is None:
            if not is_configured():
                raise CalendarError("Google Calendar não configurado.")
            from google.auth.transport.requests import AuthorizedSession
            from google.oauth2 import service_account

            try:
                credentials = service_account.Credentials.from_service_account_info(
                    _service_account_info(), scopes=SCOPES
                )
            except (ValueError, KeyError) as exc:
                raise CalendarError(f"Credenciais da conta de serviço inválidas: {exc}") from exc
            session = AuthorizedSession(credentials)
        self.session = session

    def _url(self, event_id=None):
        url = f"{API_BASE}/calendars/{quote(self.calendar_id, safe='')}/events"
        return f"{url}/{quote(event_id, safe='')}" if event_id else url

    def _request(self, method, url, **kwargs):
        try:
            response = self.session.request(method, url, timeout=self.timeout, **kwargs)
        except Exception as exc:  # network, auth (token fetch) errors
            logger.warning("Google Calendar %s failed: %s", method, exc)
            raise CalendarError(f"Falha de comunicação com o Google Calendar: {exc}") from exc
        if response.status_code >= 400:
            try:
                message = response.json().get("error", {}).get("message", "")
            except ValueError:
                message = ""
            hint = ""
            if response.status_code in (403, 404):
                hint = (" Verifique se a agenda foi compartilhada com a conta de serviço "
                        "com permissão para fazer alterações nos eventos.")
            raise CalendarError(
                f"Google Calendar recusou ({response.status_code}): {message or response.reason}.{hint}",
                status=response.status_code,
            ) from None
        return response

    def upsert(self, appointment) -> str:
        """Create or update the event; returns its Google event id."""
        body = event_body(appointment)
        if appointment.google_event_id:
            try:
                response = self._request("PUT", self._url(appointment.google_event_id), json=body)
                return response.json()["id"]
            except CalendarError as exc:
                if exc.status not in GONE:
                    raise
                # Deleted on the Google side: create it again.
        return self._request("POST", self._url(), json=body).json()["id"]

    def delete(self, event_id: str):
        try:
            self._request("DELETE", self._url(event_id))
        except CalendarError as exc:
            if exc.status in GONE:
                return  # already gone
            raise


def sync_appointment(appointment, client: CalendarClient | None = None) -> bool:
    """Push one appointment to Google. Records the outcome; never raises. Returns success."""
    from .models import Appointment

    if not is_configured() and client is None:
        return False
    try:
        event_id = (client or CalendarClient()).upsert(appointment)
    except CalendarError as exc:
        Appointment.objects.filter(pk=appointment.pk).update(google_sync_error=str(exc)[:2000])
        appointment.google_sync_error = str(exc)
        return False
    now = timezone.now()
    Appointment.objects.filter(pk=appointment.pk).update(
        google_event_id=event_id, google_synced_at=now, google_sync_error=""
    )
    appointment.google_event_id, appointment.google_synced_at, appointment.google_sync_error = event_id, now, ""
    return True


def add_to_calendar_url(appointment) -> str:
    """Public "add to Google Calendar" link the client can open (no access to our system needed)."""
    if appointment.all_day:
        dates = (f"{appointment.local_start:%Y%m%d}/"
                 f"{(appointment.local_end.date() + timedelta(days=1)):%Y%m%d}")
    else:
        fmt = "%Y%m%dT%H%M%SZ"
        dates = f"{appointment.start.astimezone(dt_timezone.utc):{fmt}}/{appointment.end.astimezone(dt_timezone.utc):{fmt}}"
    params = {"action": "TEMPLATE", "text": appointment.title, "dates": dates}
    if appointment.location:
        params["location"] = appointment.location
    return "https://calendar.google.com/calendar/render?" + urlencode(params, quote_via=quote)
