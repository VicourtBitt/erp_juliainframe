Agenda (Google Calendar)
========================

The ``agenda`` app schedules appointments (shoots, events, meetings, deliveries or anything else)
and mirrors them to your Google Calendar, so they show up on your phone.

* An appointment can **optionally** link to a :doc:`client <clients>` and/or a
  :doc:`sale <finance>`. When only a sale is chosen, the sale's client is filled in.
* **The system is the source of truth.** Creating, editing or deleting an appointment updates the
  Google event within seconds. Changes made directly in Google are **not** read back.
* **All-day** appointments cover whole days. In Google they're sent as dates, and the end date is
  exclusive, as Google expects.

Pages
-----

* **Calendar** (``/agenda/``): a month view where weeks start on Sunday, appointments are
  colour-coded by type, and multi-day appointments appear on every day they cover. Click a day to
  create an appointment on it. The page also lists upcoming appointments.
* **Appointment page** (``/agenda/<id>/``): the edit form, the Google sync status with a retry
  button, and **Avisar o cliente** (notify the client).
* **Elsewhere**: the home page, each client page and each sale page show upcoming appointments
  with an **Agendar** button that prefills the client or sale.
* **Telegram**: ``/agenda`` lists the next 7 days, and the morning digest includes
  "📅 Hoje na agenda" (today's appointments).

Telling the client
------------------

A service account on a **personal** Gmail account can't send Google invitations, so events have
no guests. Instead, **Avisar o cliente** builds a WhatsApp or e-mail message with the date and
place, plus a public *add to Google Calendar* link
(``calendar.google.com/calendar/render?action=TEMPLATE…``). The client opens that link to save the
appointment to their own calendar, without access to this system.

When Google fails
-----------------

The appointment is always saved locally. If Google refuses or can't be reached:

* the error is stored and shown on the appointment, with a **Tentar enviar de novo** button
  (retry);
* ``python manage.py agenda_sync`` re-sends every appointment that failed or changed since its last
  sync;
* if deleting in Google fails, you can retry or choose **Apagar só no sistema** (delete locally
  only);
* an event deleted on the Google side is simply created again on the next edit.

Setup (personal Google account)
-------------------------------

1. In the `Google Cloud console <https://console.cloud.google.com>`_, create a project and enable
   the **Google Calendar API** (APIs & Services → Library).
2. Create a **service account** (IAM & Admin → Service accounts). Open it → **Keys → Add key →
   JSON**, and download the file.
3. In **Google Calendar** (web) → settings of your calendar → **Share with specific people** → add
   the service account's e-mail (``…@….iam.gserviceaccount.com``) with **Make changes to events**.
4. Set in Heroku:

   * ``GOOGLE_SERVICE_ACCOUNT_JSON``: the whole content of the JSON file. A base64-encoded version
     also works.
   * ``GOOGLE_CALENDAR_ID``: your Gmail address for your main calendar, or the calendar ID shown in
     that calendar's settings (**Integrate calendar**).

The API is free at this volume. Treat the JSON key like a password: it grants write access to the
shared calendar.

Model
-----

.. autoclass:: agenda.models.Appointment
   :members: when_display, needs_sync

Google Calendar sync
--------------------

.. automodule:: agenda.google_calendar
   :members: event_body, sync_appointment, add_to_calendar_url

.. autoclass:: agenda.google_calendar.CalendarClient
   :members: upsert, delete
