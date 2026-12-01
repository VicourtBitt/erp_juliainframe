Architecture overview
=====================

Stack
-----

.. list-table::
   :widths: 25 75

   * - Web framework
     - Django 5.2, server-rendered templates with Bootstrap 5 and Chart.js (loaded from a CDN)
   * - Database
     - Any database supported by ``dj-database-url``: SQLite locally, Supabase Postgres in production
   * - File storage
     - Local disk in development; any S3-compatible service (Supabase Storage) in production
   * - Hosting
     - Heroku (gunicorn web dyno, release-phase migrations, Heroku Scheduler for daily jobs)
   * - External services
     - Google Gemini (AI), Google Calendar, Meta Marketing API, Google Ads API, Asaas (payments), Telegram Bot API, Yahoo Finance (quotes),
       Autentique / ZapSign (e-signature, embedded)

Django apps (domains)
---------------------

Each business area is a Django app. The *Domains* section has one page per app.

.. list-table::
   :header-rows: 1
   :widths: 18 82

   * - App
     - Responsibility
   * - :doc:`core <domains/core>`
     - Home page, login enforcement, navigation, shared template tags, the AI wrapper, background
       jobs, pagination and the data/keep-alive management commands
   * - :doc:`finance <domains/finance>`
     - Categories, transactions (sales and expenses) and their monthly installments; dashboard,
       audit and payment validation
   * - :doc:`clients <domains/clients>`
     - Client registry with validated CPF/CNPJ, linked to sales
   * - :doc:`agenda <domains/agenda>`
     - Appointments (shoots, meetings, deliveries…) mirrored to Google Calendar
   * - :doc:`receipts <domains/receipts>`
     - Multi-item payment receipts rendered to PDF with ReportLab
   * - :doc:`contracts <domains/contracts>`
     - AI contract creator, contract templates, archive of signed files, e-signature page
   * - :doc:`asaas <domains/asaas>`
     - Asaas charges per installment, webhook, reconciliation, automatic receipts, payment links
   * - :doc:`telegram_bot <domains/telegram>`
     - Telegram bot: queries, confirm-to-pay actions, notifications and the daily digest
   * - :doc:`ads <domains/ads>`
     - Campaign, ad set/ad group and ad metrics imported from Meta and Google Ads
   * - :doc:`market <domains/market>`
     - Stock quote lookup plus AI analysis, with search history

Request flow
------------

Every URL requires login except the login pages, static files and the two webhooks, which
authenticate with their own secret tokens. See :doc:`security`.

.. code-block:: text

   Browser ──HTTPS──▶ Heroku router ──▶ gunicorn ──▶ Django
                                                     ├─ LoginRequiredMiddleware (core)
                                                     ├─ AxesMiddleware (login lockout)
                                                     └─ views ──▶ ORM ──▶ Supabase Postgres
                                                                └──▶ default storage ──▶ Supabase Storage (S3)

   Asaas ──webhook──▶ /asaas/webhook/      (token: asaas-access-token header)
   Telegram ──webhook──▶ /telegram/webhook/ (token: X-Telegram-Bot-Api-Secret-Token header)

Slow work and the 30-second limit
---------------------------------

Heroku ends any request that takes more than 30 seconds (error ``H12``). The app handles this in
two ways:

* **AI contract generation** runs in a background thread (:func:`core.background.run_in_background`).
  The draft page polls until the contract is ready or the job failed. Jobs interrupted by a dyno
  restart are detected and can be retried. See :doc:`domains/contracts`.
* **AI calls made inside a request** (the market analysis) use a 25-second timeout
  (``AI_TIMEOUT_SECONDS``), so they fail with a clear message before Heroku cuts the request.

Daily jobs (Heroku Scheduler)
-----------------------------

.. list-table::
   :header-rows: 1
   :widths: 35 65

   * - Command
     - Purpose
   * - ``python manage.py ping_db``
     - Insert and delete a row, so a free-tier Supabase project isn't paused for inactivity
   * - ``python manage.py asaas_sync``
     - Re-read open Asaas charges, in case a webhook was missed
   * - ``python manage.py ads_sync``
     - Import the last 7 days of ad metrics from Meta and Google Ads
   * - ``python manage.py telegram_digest``
     - Morning summary of overdue items and what's due today, sent by Telegram

All management commands are listed in :doc:`operations`.
