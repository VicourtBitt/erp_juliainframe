Configuration reference
=======================

All settings come from environment variables (Heroku **Config Vars**), or from a ``.env`` file in
development. ``.env.example`` lists them with comments. Defaults are those in
``config/settings.py``.

.. note::

   Boolean variables accept ``1``, ``true``, ``yes`` or ``on`` (case-insensitive); anything else
   is false. Lists are comma-separated.

Django core
-----------

.. list-table::
   :header-rows: 1
   :widths: 32 18 50

   * - Variable
     - Default
     - Meaning
   * - ``DJANGO_DEBUG``
     - off
     - Development mode. Never enable in production.
   * - ``DJANGO_SECRET_KEY``
     - — (required when DEBUG is off)
     - Signing key for sessions and CSRF. Settings refuse to load without it in production.
   * - ``DJANGO_ALLOWED_HOSTS``
     - ``localhost,127.0.0.1``
     - Hostnames the app answers to, e.g. the ``*.herokuapp.com`` address.
   * - ``DJANGO_CSRF_TRUSTED_ORIGINS``
     - empty
     - Full origins for HTTPS form posts, e.g. ``https://myapp.herokuapp.com``.
   * - ``DATABASE_URL``
     - ``sqlite:///db.sqlite3``
     - Database URL (``dj-database-url`` format). Supabase: the Session pooler URI with
       ``?sslmode=require``.
   * - ``DJANGO_MEDIA_ROOT``
     - ``media/``
     - Local folder for uploads when no S3 storage is configured.
   * - ``DJANGO_SECURE_SSL_REDIRECT``
     - on (production)
     - Redirect HTTP to HTTPS.
   * - ``DJANGO_HSTS_SECONDS``
     - ``0``
     - HTTP Strict Transport Security max-age. Opt in only once the whole domain is served over
       HTTPS.
   * - ``DJANGO_LOG_LEVEL``
     - ``INFO``
     - Root logging level.
   * - ``MAX_CONTRACT_UPLOAD_MB``
     - ``15``
     - Maximum size of an uploaded contract file.

File storage (S3-compatible)
----------------------------

S3 storage is enabled when ``AWS_STORAGE_BUCKET_NAME`` is set; otherwise files go to
``DJANGO_MEDIA_ROOT``.

.. list-table::
   :header-rows: 1
   :widths: 32 18 50

   * - Variable
     - Default
     - Meaning
   * - ``AWS_STORAGE_BUCKET_NAME``
     - —
     - Bucket name; enables S3 storage.
   * - ``AWS_ACCESS_KEY_ID`` / ``AWS_SECRET_ACCESS_KEY``
     - —
     - S3 access key pair (Supabase: Storage → S3 Connection).
   * - ``AWS_S3_ENDPOINT_URL``
     - —
     - Supabase: ``https://<project-ref>.supabase.co/storage/v1/s3``.
   * - ``AWS_S3_REGION_NAME``
     - —
     - The project's region, e.g. ``sa-east-1``.
   * - ``AWS_S3_ADDRESSING_STYLE``
     - ``path`` when an endpoint is set
     - Supabase requires ``path``.

AI (Google Gemini)
------------------

.. list-table::
   :header-rows: 1
   :widths: 32 18 50

   * - Variable
     - Default
     - Meaning
   * - ``GEMINI_API_KEY``
     - —
     - Enables the contract creator and the market analysis.
   * - ``GEMINI_MODEL``
     - ``gemini-3.5-flash``
     - Model name.
   * - ``AI_TIMEOUT_SECONDS``
     - ``25``
     - Timeout for AI calls made inside a request; keep it under Heroku's 30 s limit.
   * - ``AI_BACKGROUND_TIMEOUT_SECONDS``
     - ``240``
     - Timeout for background contract generation.
   * - ``BACKGROUND_TASKS_SYNC``
     - off
     - Run background jobs inline instead of in a thread (used by tests).

Login protection (django-axes)
------------------------------

.. list-table::
   :header-rows: 1
   :widths: 32 18 50

   * - Variable
     - Default
     - Meaning
   * - ``AXES_ENABLED``
     - on
     - Enable the failed-login lockout.
   * - ``AXES_FAILURE_LIMIT``
     - ``5``
     - Wrong passwords (same username and IP) before the lockout.
   * - ``AXES_COOLOFF_MINUTES``
     - ``30``
     - How long the lockout lasts.
   * - ``TRUSTED_PROXY_HOPS``
     - ``1`` in production, ``0`` in DEBUG
     - Proxies in front of the app that append to ``X-Forwarded-For``: 1 for Heroku, 2 for
       Cloudflare → Heroku. See :doc:`security`.

Asaas (payments)
----------------

.. list-table::
   :header-rows: 1
   :widths: 32 18 50

   * - Variable
     - Default
     - Meaning
   * - ``ASAAS_API_KEY``
     - —
     - API key; enables charging. A sandbox key only works with ``ASAAS_ENVIRONMENT=sandbox``.
   * - ``ASAAS_ENVIRONMENT``
     - ``sandbox``
     - ``sandbox`` or ``production``; selects the default base URL.
   * - ``ASAAS_BASE_URL``
     - by environment
     - Override the API base URL (``https://api-sandbox.asaas.com/v3`` /
       ``https://api.asaas.com/v3``).
   * - ``ASAAS_WEBHOOK_TOKEN``
     - —
     - Token configured on the Asaas webhook; the webhook refuses every call without it.
   * - ``ASAAS_TIMEOUT``
     - ``20``
     - HTTP timeout (seconds) for Asaas API calls.
   * - ``ASAAS_AUTO_RECEIPT``
     - on
     - Generate the PDF receipt when a payment is confirmed.
   * - ``RECEIPT_PAYEE_NAME`` / ``RECEIPT_PAYEE_DOCUMENT`` / ``RECEIPT_LOCATION``
     - — (fall back to the last receipt)
     - Issuer data printed on automatic receipts.

Telegram bot
------------

.. list-table::
   :header-rows: 1
   :widths: 32 18 50

   * - Variable
     - Default
     - Meaning
   * - ``TELEGRAM_BOT_TOKEN``
     - —
     - Token from @BotFather; enables the bot.
   * - ``TELEGRAM_WEBHOOK_SECRET``
     - —
     - Random string Telegram must send on every webhook call.
   * - ``TELEGRAM_ALLOWED_CHAT_IDS``
     - empty
     - Chat IDs allowed to use the bot. While empty, ``/start`` only replies with the sender's
       chat ID.

Google Calendar (agenda)
------------------------

.. list-table::
   :header-rows: 1
   :widths: 32 18 50

   * - Variable
     - Default
     - Meaning
   * - ``GOOGLE_SERVICE_ACCOUNT_JSON``
     - —
     - Service account key: the JSON file's content, raw or base64. Enables the sync.
   * - ``GOOGLE_CALENDAR_ID``
     - —
     - Calendar shared with the service account; for your main calendar, your Gmail address.

Ads (Meta and Google Ads)
-------------------------

.. list-table::
   :header-rows: 1
   :widths: 32 18 50

   * - Variable
     - Default
     - Meaning
   * - ``META_ACCESS_TOKEN``
     - —
     - System-user token with ``ads_read``.
   * - ``META_AD_ACCOUNT_IDS``
     - —
     - Ad account IDs, comma-separated (``act_`` optional).
   * - ``META_API_VERSION``
     - ``v23.0``
     - Graph API version.
   * - ``META_RESULT_ACTION_TYPES``
     - leads + messaging conversations
     - Action types counted as "results".
   * - ``GOOGLE_ADS_DEVELOPER_TOKEN``
     - —
     - From Google Ads → API Center (needs approval for real accounts).
   * - ``GOOGLE_ADS_CLIENT_ID`` / ``GOOGLE_ADS_CLIENT_SECRET``
     - —
     - OAuth client (Desktop app).
   * - ``GOOGLE_ADS_REFRESH_TOKEN``
     - —
     - Refresh token for a user with access to the account (scope ``adwords``).
   * - ``GOOGLE_ADS_CUSTOMER_IDS``
     - —
     - Ad account number(s), dashes allowed.
   * - ``GOOGLE_ADS_LOGIN_CUSTOMER_ID``
     - —
     - Manager (MCC) account number, when access goes through it.
   * - ``GOOGLE_ADS_API_VERSION``
     - ``v21``
     - Google Ads API version.

E-signature links
-----------------

.. list-table::
   :header-rows: 1
   :widths: 32 18 50

   * - Variable
     - Default
     - Meaning
   * - ``AUTENTIQUE_URL``
     - Autentique documents panel
     - Page embedded in the Autentique tab of the signatures page.
   * - ``ZAPSIGN_URL``
     - ZapSign new-document page
     - Page embedded in the ZapSign tab.

Legacy import only
------------------

Used once by ``import_legacy`` (see :ref:`legacy-import`); remove them afterwards.

* ``SUPABASE_URL``, ``SUPABASE_KEY``: the old Streamlit Supabase project (service role key).
* ``MONGO_URI``, ``MONGO_DB``: the old MongoDB. ``ping_db`` also pings MongoDB while these are set.
