import base64
import json
from datetime import date, datetime, timedelta
from io import StringIO
from unittest import mock
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from agenda import google_calendar as gcal
from agenda.models import Appointment
from clients.models import Client
from finance.models import Category, EntryType, Transaction

TZ = timezone.get_default_timezone()
SA_JSON = json.dumps({"type": "service_account", "client_email": "bot@proj.iam.gserviceaccount.com"})


def aware(*args):
    return timezone.make_aware(datetime(*args), TZ)


class FakeResponse:
    def __init__(self, status=200, body=None):
        self.status_code, self._body, self.reason = status, body or {}, "x"

    def json(self):
        return self._body


class FakeGoogle:
    """Records calls and answers like the Calendar API."""

    def __init__(self):
        self.calls, self.events, self.fail_with = [], {}, None
        self.n = 0

    def request(self, method, url, timeout=None, json=None):
        self.calls.append((method, url, json))
        if self.fail_with:
            return FakeResponse(*self.fail_with)
        event_id = url.rsplit("/events", 1)[1].lstrip("/")
        if method == "POST":
            self.n += 1
            self.events[f"ev{self.n}"] = json
            return FakeResponse(200, {"id": f"ev{self.n}"})
        if method == "PUT":
            if event_id not in self.events:
                return FakeResponse(404, {"error": {"message": "Not Found"}})
            self.events[event_id] = json
            return FakeResponse(200, {"id": event_id})
        if method == "DELETE":
            if self.events.pop(event_id, None) is None:
                return FakeResponse(410, {"error": {"message": "Deleted"}})
            return FakeResponse(204)
        raise AssertionError(method)


@override_settings(GOOGLE_SERVICE_ACCOUNT_JSON=SA_JSON, GOOGLE_CALENDAR_ID="ju@gmail.com")
class AgendaTestCase(TestCase):
    def setUp(self):
        self.google = FakeGoogle()
        real_init = gcal.CalendarClient.__init__

        def init(client, session=None, calendar_id=None, timeout=10):
            real_init(client, session=self.google, calendar_id=calendar_id, timeout=timeout)

        patcher = mock.patch.object(gcal.CalendarClient, "__init__", init)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client.force_login(get_user_model().objects.create_user("ju", password="pw"))
        self.ana = Client.objects.create(name="Ana Souza", document="52998224725", phone="(51) 99999-8888",
                                         email="ana@example.com")

    def post_form(self, pk=None, **overrides):
        data = {"title": "Ensaio gestante", "kind": "session", "start": "2026-12-10T14:00",
                "end": "2026-12-10T16:00", "location": "Parque Farroupilha", "client": self.ana.pk,
                "description": "Levar figurino"}
        data.update(overrides)
        url = reverse("agenda:edit", args=[pk]) if pk else reverse("agenda:create")
        return self.client.post(url, data)


class AppointmentCrudTests(AgendaTestCase):
    def test_create_pushes_event_to_google(self):
        response = self.post_form()
        appt = Appointment.objects.get()
        self.assertRedirects(response, appt.get_absolute_url())
        self.assertEqual(appt.google_event_id, "ev1")
        self.assertIsNotNone(appt.google_synced_at)
        method, url, body = self.google.calls[0]
        self.assertEqual(method, "POST")
        self.assertEqual(url, "https://www.googleapis.com/calendar/v3/calendars/ju%40gmail.com/events")
        self.assertEqual(body["summary"], "Ensaio gestante")
        self.assertEqual(body["start"], {"dateTime": "2026-12-10T14:00:00-03:00", "timeZone": "America/Sao_Paulo"})
        self.assertEqual(body["end"]["dateTime"], "2026-12-10T16:00:00-03:00")
        self.assertIn("Cliente: Ana Souza ((51) 99999-8888 · ana@example.com)", body["description"])
        self.assertIn("Levar figurino", body["description"])
        self.assertEqual(body["extendedProperties"]["private"]["jucontract_appointment_id"], str(appt.pk))
        self.assertNotIn("attendees", body)

    def test_edit_updates_same_event(self):
        self.post_form()
        appt = Appointment.objects.get()
        self.post_form(appt.pk, title="Ensaio remarcado", start="2026-12-11T09:00", end="2026-12-11T10:00")
        method, url, body = self.google.calls[-1]
        self.assertEqual((method, url.rsplit("/", 1)[1]), ("PUT", "ev1"))
        self.assertEqual(self.google.events["ev1"]["summary"], "Ensaio remarcado")

    def test_event_deleted_in_google_is_recreated(self):
        self.post_form()
        appt = Appointment.objects.get()
        self.google.events.clear()
        self.post_form(appt.pk, title="De novo")
        appt.refresh_from_db()
        self.assertEqual(appt.google_event_id, "ev2")

    def test_all_day_uses_dates_with_exclusive_end(self):
        self.post_form(all_day="on", start="2026-12-20T10:00", end="2026-12-21T10:00", title="Casamento")
        appt = Appointment.objects.get()
        self.assertEqual((appt.local_start.hour, appt.local_end.hour), (0, 23))
        body = self.google.calls[0][2]
        self.assertEqual(body["start"], {"date": "2026-12-20"})
        self.assertEqual(body["end"], {"date": "2026-12-22"})
        self.assertEqual(appt.when_display, "20/12/2026 a 21/12/2026 (dia inteiro)")

    def test_end_before_start_is_rejected(self):
        response = self.post_form(end="2026-12-10T13:00")
        self.assertContains(response, "O fim deve ser depois do início")
        self.assertFalse(Appointment.objects.exists())

    def test_sale_client_is_used_by_default(self):
        cat = Category.objects.create(name="Ensaio", type=EntryType.SALE)
        tx = Transaction.create_with_installments(description="Ensaio X", category=cat, total_amount=100,
                                                  transaction_date=date(2026, 12, 1), installments_count=1,
                                                  client=self.ana)
        self.post_form(client="", transaction=tx.pk)
        appt = Appointment.objects.get()
        self.assertEqual(appt.client, self.ana)
        self.assertIn("Venda: Ensaio X", self.google.calls[0][2]["description"])
        self.assertContains(self.client.get(reverse("finance:transaction_detail", args=[tx.pk])), "Ensaio gestante")

    def test_google_failure_keeps_local_and_allows_retry(self):
        self.google.fail_with = (403, {"error": {"message": "Forbidden"}})
        response = self.post_form()
        appt = Appointment.objects.get()
        self.assertRedirects(response, appt.get_absolute_url())
        self.assertIn("compartilhada com a conta de serviço", appt.google_sync_error)
        self.assertContains(self.client.get(appt.get_absolute_url()), "Tentar enviar de novo")
        self.google.fail_with = None
        self.client.post(reverse("agenda:sync", args=[appt.pk]))
        appt.refresh_from_db()
        self.assertEqual((appt.google_sync_error, appt.google_event_id), ("", "ev1"))

    def test_delete_removes_google_event(self):
        self.post_form()
        appt = Appointment.objects.get()
        self.client.post(reverse("agenda:delete", args=[appt.pk]))
        self.assertFalse(Appointment.objects.exists())
        self.assertEqual(self.google.calls[-1][0], "DELETE")
        self.assertEqual(self.google.events, {})

    def test_delete_when_google_fails_offers_local_only(self):
        self.post_form()
        appt = Appointment.objects.get()
        self.google.fail_with = (500, {"error": {"message": "Backend Error"}})
        response = self.client.post(reverse("agenda:delete", args=[appt.pk]))
        self.assertContains(response, "Apagar só no sistema")
        self.assertTrue(Appointment.objects.exists())
        self.client.post(reverse("agenda:delete", args=[appt.pk]), {"local_only": "1"})
        self.assertFalse(Appointment.objects.exists())

    def test_delete_already_gone_in_google(self):
        self.post_form()
        self.google.events.clear()
        self.client.post(reverse("agenda:delete", args=[Appointment.objects.get().pk]))
        self.assertFalse(Appointment.objects.exists())

    @override_settings(GOOGLE_SERVICE_ACCOUNT_JSON="", GOOGLE_CALENDAR_ID="")
    def test_works_without_google(self):
        self.post_form()
        appt = Appointment.objects.get()
        self.assertEqual((appt.google_event_id, self.google.calls), ("", []))
        self.assertContains(self.client.get(reverse("agenda:month")), "ficam só no sistema")


class AgendaPagesTests(AgendaTestCase):
    def setUp(self):
        super().setUp()
        Appointment.objects.create(title="Reunião Acme", kind="meeting", start=aware(2026, 12, 3, 10),
                                   end=aware(2026, 12, 3, 11), client=self.ana)
        Appointment.objects.create(title="Festival", kind="event", all_day=True,
                                   start=aware(2026, 12, 30, 0), end=aware(2027, 1, 2, 23, 59, 59))

    def test_month_grid(self):
        response = self.client.get(reverse("agenda:month"), {"mes": "2026-12"})
        self.assertContains(response, "Dezembro de 2026")
        self.assertContains(response, "10:00 Reunião Acme")
        days_with_festival = [d["date"] for w in response.context["grid"] for d in w
                              if any(a.title == "Festival" for a in d["items"])]
        self.assertEqual(days_with_festival[0], date(2026, 12, 30))
        self.assertEqual(len(days_with_festival), 4)  # spans into January's first days shown in the grid
        self.assertContains(response, "?mes=2026-11")
        self.assertContains(response, "?mes=2027-01")
        self.assertEqual(self.client.get(reverse("agenda:month"), {"mes": "lixo"}).status_code, 200)

    def test_prefill_from_query(self):
        response = self.client.get(reverse("agenda:create"), {"data": "2026-12-15", "cliente": self.ana.pk})
        form = response.context["form"]
        self.assertEqual(timezone.localtime(form.initial["start"]).strftime("%d/%m %H:%M"), "15/12 09:00")
        self.assertEqual(form.initial["client"], self.ana.pk)

    @mock.patch("django.utils.timezone.now", return_value=aware(2026, 12, 1, 8))
    def test_upcoming_on_home_and_client(self, _):
        self.assertContains(self.client.get(reverse("core:home")), "Reunião Acme")
        response = self.client.get(self.ana.get_absolute_url())
        self.assertContains(response, "Reunião Acme")
        self.assertNotContains(response, "Festival")
        self.assertContains(response, f"/agenda/novo/?cliente={self.ana.pk}")

    def test_share_message_for_client(self):
        appt = Appointment.objects.get(title="Reunião Acme")
        response = self.client.get(appt.get_absolute_url())
        share = response.context["share"]
        self.assertIn("Olá, Ana!", share["text"])
        self.assertIn("📅 03/12/2026, 10:00–11:00", share["text"])
        self.assertTrue(share["whatsapp_url"].startswith("https://wa.me/5551999998888?text="))
        self.assertTrue(share["has_email"])


class HelperTests(TestCase):
    def test_add_to_calendar_url(self):
        appt = Appointment(title="Ensaio", start=aware(2026, 12, 10, 14), end=aware(2026, 12, 10, 16),
                           location="Parque")
        url = urlparse(gcal.add_to_calendar_url(appt))
        query = parse_qs(url.query)
        self.assertEqual(url.netloc, "calendar.google.com")
        self.assertEqual(query["dates"][0], "20261210T170000Z/20261210T190000Z")
        self.assertEqual((query["text"][0], query["location"][0], query["action"][0]), ("Ensaio", "Parque", "TEMPLATE"))
        all_day = Appointment(title="X", all_day=True, start=aware(2026, 12, 20, 0), end=aware(2026, 12, 20, 23, 59, 59))
        self.assertEqual(parse_qs(urlparse(gcal.add_to_calendar_url(all_day)).query)["dates"][0], "20261220/20261221")

    def test_service_account_json_raw_or_base64(self):
        with override_settings(GOOGLE_SERVICE_ACCOUNT_JSON=SA_JSON):
            self.assertEqual(gcal.service_account_email(), "bot@proj.iam.gserviceaccount.com")
        with override_settings(GOOGLE_SERVICE_ACCOUNT_JSON=base64.b64encode(SA_JSON.encode()).decode()):
            self.assertEqual(gcal.service_account_email(), "bot@proj.iam.gserviceaccount.com")
        with override_settings(GOOGLE_SERVICE_ACCOUNT_JSON="not json!"):
            self.assertEqual(gcal.service_account_email(), "")

    @override_settings(GOOGLE_SERVICE_ACCOUNT_JSON=SA_JSON, GOOGLE_CALENDAR_ID="ju@gmail.com")
    def test_invalid_credentials_raise_calendar_error(self):
        with self.assertRaises(gcal.CalendarError):
            gcal.CalendarClient()  # no private key in SA_JSON

    def test_needs_sync(self):
        appt = Appointment(start=aware(2026, 1, 1, 9), end=aware(2026, 1, 1, 10))
        appt.updated_at = timezone.now()
        self.assertTrue(appt.needs_sync)
        appt.google_synced_at = appt.updated_at + timedelta(seconds=5)
        self.assertFalse(appt.needs_sync)


class SyncCommandAndTelegramTests(AgendaTestCase):
    def test_agenda_sync_command(self):
        self.google.fail_with = (500, {})
        self.post_form()
        self.post_form(title="Outro")
        self.google.fail_with = None
        out = StringIO()
        call_command("agenda_sync", stdout=out)
        self.assertIn("2 de 2", out.getvalue())
        self.assertFalse(Appointment.objects.exclude(google_sync_error="").exists())
        call_command("agenda_sync", stdout=out)
        self.assertIn("0 de 0", out.getvalue())

    @mock.patch("django.utils.timezone.localdate", return_value=date(2026, 12, 10))
    def test_telegram_agenda_and_digest(self, _):
        from telegram_bot.handlers import digest_text, handle_text

        Appointment.objects.create(title="Ensaio <gestante>", kind="session", start=aware(2026, 12, 10, 14),
                                   end=aware(2026, 12, 10, 16), client=self.ana, location="Parque")
        Appointment.objects.create(title="Longe", start=aware(2026, 12, 30, 9), end=aware(2026, 12, 30, 10))
        reply = handle_text("/agenda")
        self.assertIn("• 10/12 14:00–16:00 · <b>Ensaio &lt;gestante&gt;</b> · Ana Souza · Parque", reply.text)
        self.assertNotIn("Longe", reply.text)
        digest = digest_text()
        self.assertIn("Hoje na agenda", digest)
        self.assertIn("Ensaio &lt;gestante&gt;", digest)
