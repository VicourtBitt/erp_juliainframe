# JuContract ERP (Django)

Contract manager and mini-ERP for a small creative business: cash flow with installments, payment
receipts, an AI contract drafter, a contract archive and an AI market analyst.

This is a Django port of the Streamlit app [`st_jucontract`](https://github.com/VicourtBitt/st_jucontract).
The UI is in Brazilian Portuguese.

**Documentation:** https://vicourtbitt.github.io/erp_juliainframe/. It covers deployment,
configuration, and what each domain and model does. Build it locally with
`pip install -r docs/requirements.txt && python -m sphinx -b html docs docs/_build/html`.

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # set GEMINI_API_KEY to use the AI features
python manage.py migrate
python manage.py seed_demo      # optional: sample data + user demo / demo12345
python manage.py createsuperuser
python manage.py runserver
```

Run the tests with `python manage.py test`.

WeasyPrint (contract PDF export) needs the Pango system libraries. On Debian/Ubuntu, install
`libpango-1.0-0 libpangoft2-1.0-0`. On macOS, run `brew install pango`.

## Module map (Streamlit → Django)

| Streamlit page | Django app / URL | Notes |
|---|---|---|
| `main.py` home | `core` · `/` | Now a real overview: monthly KPIs, overdue and upcoming installments, recent receipts. |
| `views/sales.py` | `finance` · `/financeiro/` | KPIs, 4 charts (Chart.js), new entry form, validate pending receipts/expenses, "pay all of the month". |
| `views/transactions.py` | `finance` · `/financeiro/auditoria/` | Transactions, installments (with status filter) and per-category tabs; transaction detail/edit/delete. |
| *(Supabase only)* | `finance` · `/financeiro/categorias/` | Category CRUD. The old app had no screen for this. |
| `views/receipt.py` | `receipts` · `/recibos/` | Multi-item receipts, ReportLab PDF, filters, edit (regenerates PDF), delete. |
| `views/creator.py` | `contracts` · `/contratos/criador/` | AI drafting from free text or a template; drafts are now **saved** (`/contratos/gerados/`). |
| `views/contract_manager.py` | `contracts` · `/contratos/modelos/` | Template CRUD. The two hardcoded photography bases are seeded by a migration. |
| `views/analyzer.py` + `components/upload_form.py` | `contracts` · `/contratos/arquivo/` | Upload, filter, preview, download, edit, delete. |
| `views/autentique.py`, `views/zapsign.py` | `contracts` · `/contratos/assinaturas/` | One page with both providers embedded in tabs (as before), plus an "open in new tab" fallback. |
| `views/market.py` | `market` · `/mercado/` | yfinance quote + Gemini analysis, persisted history, Chart.js price chart. |
| `ping_dbs.py` | `python manage.py ping_db` | Keep-alive for free-tier databases (see below). Fails loudly instead of only printing. |

## What was refactored (and why)

- **One database instead of Supabase + MongoDB.** All data lives in the Django ORM (SQLite locally,
  Postgres via `DATABASE_URL`). Files are `FileField`s instead of binaries inside Mongo documents.
- **Authentication.** The Streamlit app was open to anyone with the URL. Every page now requires
  login (`core/middleware.py`). Users are managed in `/admin/`.
- **Money as `Decimal`, not float.** The installment split rounds to cents and the last installment
  absorbs the difference, so installments always add up to the total.
- **"Overdue" status actually works.** The old styling expected an `overdue` status that was never
  stored. It is now derived from the date (pending and past due) and shown everywhere.
- **Payments can be reverted** ("Estornar"). Editing a transaction rebuilds its schedule, but only
  while none of its installments are paid.
- **Destructive actions** use POST plus a confirmation step. Before, a single click deleted
  contracts, receipts and templates.
- **AI contract creator:**
  - Generated contracts are persisted, with draft and final states. They can be edited as HTML,
    downloaded as PDF, DOCX or HTML, and saved to the contract archive as a PDF.
  - The fields to fill are read from the template itself. The model's JSON list is only a fallback,
    so mismatches no longer leave placeholders unrendered.
  - Templates render in a Jinja **sandbox** with autoescaping, and `<script>` tags are stripped.
    Previews are served with a `Content-Security-Policy: sandbox` header.
  - The prompt no longer injects the CSS twice or wraps itself in JSON for no reason.
  - The DOCX export no longer prints the CSS as body text.
- **Market analysis:**
  - Ticker detection is fixed. The old rule appended `.SA` to anything of 6 characters or fewer,
    which broke `AAPL` and `MSFT`.
  - The real currency is displayed.
  - Recent closing prices go into the prompt.
  - AI markdown is sanitised before rendering.
  - Quotes are cached for 10 minutes.
- **Receipts** use proper line items (`ReceiptItem`). The PDF uses a Portuguese long date without
  depending on the server locale, and the payee is prefilled from the last receipt.
- `requirements.txt` went from about 160 pinned packages to the ones the project actually uses.

## Migrating your existing data

The importer writes to the database in `DATABASE_URL` and to the configured file storage. Rehearse
it locally first (SQLite and `media/`, then delete both), then run it once against production:

```bash
SUPABASE_URL=... SUPABASE_KEY=... MONGO_URI=... MONGO_DB=... \
  python manage.py import_legacy --dry-run   # check first
SUPABASE_URL=... SUPABASE_KEY=... MONGO_URI=... MONGO_DB=... \
  python manage.py import_legacy
```

In production, set `DATABASE_URL` and the storage variables (see below) in the same environment. A
dry run rolls back the database but not uploaded files, so empty the bucket after one.

The target can be the **same Supabase project** the Streamlit app used. Django's tables are
prefixed with the app name (`finance_transaction`, `receipts_receipt`, `auth_user`, `django_*`...),
so they don't clash with the old `categories`, `transactions`, `installments`, `contract_template`,
`search_history` and `ping` tables. Drop the old tables once the import is verified.

### Supabase as database and file storage

- **Database:** `DATABASE_URL` = the **Session pooler** connection string (Project Settings →
  Database), with `?sslmode=require` appended. The direct `db.<ref>.supabase.co` host is IPv6-only,
  which Heroku can't reach.
- **Files:** create a private bucket and S3 access keys (Storage → Settings → S3 connection). Then
  set:
  - `AWS_STORAGE_BUCKET_NAME`
  - `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`
  - `AWS_S3_REGION_NAME` (the project's region)
  - `AWS_S3_ENDPOINT_URL=https://<project-ref>.supabase.co/storage/v1/s3`

  Path-style addressing, which Supabase requires, is selected automatically when an endpoint is set.
  No AWS account is involved; these are just the S3 protocol's variable names.

The importer reads Supabase `categories`, `transactions`, `installments`, `contract_template` and
`search_history`, plus Mongo `contracts_dashboard` and `receipts_dashboard`. Issued receipt PDFs are
kept as they were, not re-rendered. Transactions without a category go to a "Sem Categoria"
category.

## Agenda and Google Calendar

`/agenda/` is a month calendar of appointments: shoots, events, meetings, deliveries and so on. An
appointment can optionally be linked to a client or a sale. Each create, edit or delete is pushed
to your Google Calendar through a service account; changes made in Google are not read back.

On a personal Gmail account the service account can't invite guests. Instead, the appointment page
builds a WhatsApp or e-mail message for the client with an "add to Google Calendar" link.

To set it up, enable the Calendar API, create a service account and a JSON key, and share your
calendar with the service account's e-mail ("make changes to events"). Then set
`GOOGLE_SERVICE_ACCOUNT_JSON` and `GOOGLE_CALENDAR_ID`. The step-by-step guide is in the
documentation's Agenda page. `python manage.py agenda_sync` re-sends anything that failed.

## Ads (Meta + Google Ads)

`/anuncios/` shows spend, impressions, clicks, CTR, CPC and results for each campaign, ad set or
ad group, and ad, from Meta and Google Ads. You can filter by platform and period; there's a daily
chart and a page per campaign. Telegram has `/anuncios`, and the morning digest includes
yesterday's spend.

- `python manage.py ads_sync` re-imports the last 7 days. Schedule it daily.
- **Meta** needs a system-user token with `ads_read` and the ad account IDs.
- **Google Ads** needs an approved developer token, an OAuth client and a refresh token, and the
  customer IDs.

The step-by-step setup is in the documentation's "Ads" page.

## Telegram bot

You can check the finances and mark payments from Telegram. Every answer is an exact query over
the app's data; nothing is generated by AI.

| Command | What it shows |
|---|---|
| `/pendentes` | This month's open receivables and payables, with totals |
| `/atrasados` | Overdue installments |
| `/semana` | What's due in the next 7 days |
| `/resumo` | The month's figures (like the dashboard) |
| `/saldo` | Asaas balance |
| `/cliente <nome ou CPF/CNPJ>` | A client's open installments, plus their payment links to forward |

- **Marking installments paid.** Listed installments have **✅ #n** buttons. Each one asks for
  confirmation before marking the installment paid. If the installment still has an open Asaas
  charge, the reply warns about it.
- **Notifications.** "💰 Pagamento recebido" is sent when Asaas confirms a payment.
  `python manage.py telegram_digest` sends a morning summary of what's overdue and due today. It
  sends nothing when there's nothing to report; `--always` sends a message anyway.

**Security**

- Telegram must send the `TELEGRAM_WEBHOOK_SECRET` on every call.
- Only the chat IDs in `TELEGRAM_ALLOWED_CHAT_IDS` get answers; anyone else is ignored.
- Data-changing actions always ask for confirmation.

**Setup**

1. In Telegram, talk to **@BotFather**, send `/newbot` and copy the token.
2. Set `TELEGRAM_BOT_TOKEN` and a random `TELEGRAM_WEBHOOK_SECRET`, then deploy.
3. Register the webhook and the command menu:
   `python manage.py telegram_setup https://<your-app>/telegram/webhook/`
4. Send `/start` to your bot. While no chat is allowed, it replies with your chat ID. Put that ID in
   `TELEGRAM_ALLOWED_CHAT_IDS`.
5. Schedule `python manage.py telegram_digest` daily on Heroku Scheduler, at a morning hour.
   Scheduler times are in UTC; 11:00 UTC is 08:00 in Brasília.

To check or remove the webhook, use `telegram_setup --info` or `telegram_setup --delete`.

## Clients and Asaas payments

`/clientes/` holds the client registry (CPF/CNPJ validated). A sale linked to a client can be
charged through [Asaas](https://www.asaas.com) from its page in the audit:

- **One Asaas charge per pending installment.** Pix, boleto, card or "customer chooses". Past due
  dates are charged with today's date, because Asaas doesn't accept past ones. The client is
  created in Asaas on the first charge.
- **Webhook (`/asaas/webhook/`).** Installments are marked paid, reverted on refunds or chargebacks,
  and charges are marked cancelled. Events are authenticated by the `asaas-access-token` header,
  stored, and processed only once, even when Asaas resends them.
- **Automatic receipt.** When a payment is confirmed, a PDF receipt is generated for the
  installment. Set `RECEIPT_PAYEE_NAME`, `RECEIPT_PAYEE_DOCUMENT` and `RECEIPT_LOCATION`, or issue
  one receipt manually first so they can be copied from it. `ASAAS_AUTO_RECEIPT=0` turns this off.
- **Sending payment links.** The sale page has an "Enviar links de pagamento" panel. It builds a
  message with one Asaas invoice link per open installment, with WhatsApp (`wa.me`), e-mail
  (`mailto:`) and copy buttons. Each charge's Pix/boleto page can send just that installment. The
  app doesn't send anything itself: the buttons open your own WhatsApp or mail app. Paid and
  cancelled charges are left out of the message.
- **Reconciliation.** `python manage.py asaas_sync` re-reads every open charge, in case a webhook
  was missed. Schedule it daily next to `ping_db`. The `/asaas/` page shows the balance, charges,
  recent webhook events and a "sync now" button.

Setup (sandbox first):

1. Create an API key in the Asaas panel (Integrações → Chave de API). Set `ASAAS_API_KEY` and
   `ASAAS_ENVIRONMENT=sandbox`.
2. Create a payments webhook pointing to `https://<your-app>/asaas/webhook/`. Give it a token and
   set the same value in `ASAAS_WEBHOOK_TOKEN`.
3. Charge a test sale, then simulate the payment in the sandbox panel.

> The API details (base URLs, `access_token` header, field names, status and event names) live in
> `asaas/client.py` and `asaas/constants.py`. They were written from knowledge of the Asaas v3 API
> without access to the docs, and tested only against a fake API. Verify them against
> https://docs.asaas.com in the sandbox before going to production.

## Login brute-force protection

[django-axes](https://django-axes.readthedocs.io) guards both `/login/` and `/admin/login/`:

- After `AXES_FAILURE_LIMIT` (default 5) wrong passwords for the same username from the same IP,
  that combination is blocked for `AXES_COOLOFF_MINUTES` (default 30). The blocked page returns
  HTTP 429, even if the correct password is entered next.
- A successful login resets the counter. Other users and other IPs are not affected.
- Attempts and lockouts are listed in the admin under **Axes**.
- To unlock early, run `python manage.py axes_reset`. To unlock a single user, run
  `python manage.py axes_reset_username <user>`.

The client IP comes from the entry that Heroku's router appends to `X-Forwarded-For`
(`TRUSTED_PROXY_HOPS=1`, the production default). The values a client puts in that header itself
are ignored, so faking it doesn't dodge the lockout. Set `TRUSTED_PROXY_HOPS=2` if you put
Cloudflare in front of Heroku.

## Deploying (Heroku-like)

- The `Procfile` runs migrations on release and serves the app with gunicorn. WhiteNoise serves the
  static files.
- Set `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `DATABASE_URL`
  and `GEMINI_API_KEY`.
- Heroku's disk is ephemeral, so uploaded contracts and receipt PDFs need object storage. Install
  `django-storages[boto3]` and set `AWS_STORAGE_BUCKET_NAME` and the related variables. This works
  with any S3-compatible service, including Supabase Storage and Cloudflare R2.
- For WeasyPrint on Heroku, add the `heroku-community/apt` buildpack. It installs the packages
  listed in `Aptfile`.

## Keeping a free-tier Supabase project awake

Supabase pauses free-tier projects after a period of inactivity. `ping_db` inserts a row and
deletes it again through the app's own database connection (`DATABASE_URL`). If `MONGO_URI` and
`MONGO_DB` are set and `pymongo` is installed, it does the same in MongoDB (`--skip-mongo` turns
that off).

On Heroku, add the Heroku Scheduler add-on and create a daily job:

```bash
python manage.py ping_db
```

The command exits with an error when a ping fails, so failures show up in the scheduler logs.

