Operations
==========

Management commands
-------------------

Run them locally with ``python manage.py <command>``, or on Heroku through **More → Run console**
(or ``heroku run python manage.py <command>``).

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Command
     - What it does
   * - ``migrate``
     - Apply database migrations. Runs automatically in Heroku's release phase.
   * - ``createsuperuser``
     - Create a login with admin access.
   * - ``ping_db [--skip-mongo]``
     - Insert and delete a row so a free-tier Supabase project isn't paused for inactivity. It
       also pings MongoDB while ``MONGO_URI`` and ``MONGO_DB`` are set. Exits with an error on
       failure, so the Scheduler log shows it.
   * - ``asaas_sync``
     - Re-read every open Asaas charge and mirror its status (safety net for missed webhooks).
   * - ``telegram_setup <url> | --info | --delete``
     - Register, inspect or remove the Telegram webhook and the command menu.
   * - ``ads_sync [--days N] [--platform meta|google]``
     - Import ad metrics (default: last 7 days, replacing them so late corrections are picked up).
   * - ``agenda_sync``
     - Re-send to Google Calendar the appointments that failed or changed since their last sync.
   * - ``telegram_digest [--always]``
     - Send the morning summary to the allowed Telegram chats.
   * - ``import_legacy [--dry-run] [--skip-supabase] [--skip-mongo] [--allow-existing]``
     - One-off import from the Streamlit app (see below).
   * - ``axes_reset`` / ``axes_reset_username <user>``
     - Lift login lockouts, for everyone or for one user.
   * - ``seed_demo``
     - Development only: sample data and the user ``demo`` / ``demo12345``.

Recommended Heroku Scheduler jobs, all daily: ``ping_db``, ``asaas_sync``, ``ads_sync`` and ``telegram_digest``
(at 11:00 UTC = 08:00 in Brasília).

.. _legacy-import:

Importing the Streamlit data
----------------------------

``import_legacy`` reads the old Supabase tables (``categories``, ``transactions``,
``installments``, ``contract_template``, ``search_history``) and MongoDB collections
(``contracts_dashboard``, ``receipts_dashboard``). It writes them into the database in
``DATABASE_URL`` and the configured file storage.

* Issued receipt PDFs are kept as they were, not re-rendered.
* Transactions without a category go to a "Sem Categoria" category.
* The command refuses to run if the target already has transactions, receipts or contracts, to
  avoid duplicates. ``--allow-existing`` overrides this.

Steps:

1. **Rehearse locally** (SQLite and ``media/``), with only the legacy variables set:

   .. code-block:: bash

      SUPABASE_URL=... SUPABASE_KEY=... MONGO_URI=... MONGO_DB=... python manage.py import_legacy

   Check the data, then delete ``db.sqlite3`` and ``media/``.
2. **Production**: temporarily add ``SUPABASE_URL``, ``SUPABASE_KEY`` (service role), ``MONGO_URI``
   and ``MONGO_DB`` to the Heroku Config Vars. In MongoDB Atlas, temporarily allow ``0.0.0.0/0``
   under Network Access, because Heroku's IPs change. Then run
   ``python manage.py import_legacy --dry-run`` and check the counts.
3. A dry run rolls back the database but **not** uploaded files, so empty the bucket.
4. Run ``python manage.py import_legacy``.
5. Verify the data in the app, then remove the four variables and the Atlas rule.

Removing the old tables
~~~~~~~~~~~~~~~~~~~~~~~

Django's tables are prefixed with the app name (``finance_*``, ``receipts_*``, ``auth_*``,
``django_*``…), so they live next to the Streamlit tables without clashing. Once the import is
verified, drop the old tables. Children go first because of their foreign keys:

.. code-block:: sql

   DROP TABLE IF EXISTS installments;
   DROP TABLE IF EXISTS transactions;
   DROP TABLE IF EXISTS categories;
   DROP TABLE IF EXISTS contract_template;
   DROP TABLE IF EXISTS search_history;
   DROP TABLE IF EXISTS ping;

Turn off any old Heroku Scheduler job that runs the Streamlit ``ping_dbs.py`` before dropping
``ping``.

Backups
-------

The Supabase free tier has no point-in-time restore. Before migrations or the import, take a dump
with ``pg_dump`` using the session pooler connection string.
