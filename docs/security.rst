Security
========

Authentication
--------------

* Every page requires login (:class:`core.middleware.LoginRequiredMiddleware`). The public paths are
  ``/login/``, ``/admin/``, ``/static/`` and the two webhooks.
* Wrong usernames and wrong passwords get the same error message, so valid usernames can't be
  discovered. There is no "forgot password" flow.
* Passwords are hashed with PBKDF2. Production uses HTTPS redirects and secure session and CSRF
  cookies.

Brute-force protection
~~~~~~~~~~~~~~~~~~~~~~

``django-axes`` protects ``/login/`` and ``/admin/login/``:

* After ``AXES_FAILURE_LIMIT`` (5) wrong passwords for the same **username and IP**, that pair is
  blocked for ``AXES_COOLOFF_MINUTES`` (30). The lockout page returns HTTP 429, even if the right
  password is entered next.
* A successful login resets the counter. Attempts are listed in the admin, and
  ``python manage.py axes_reset`` lifts lockouts.

**Client IP.** Proxies *append* to ``X-Forwarded-For``, so anything to the left of the entries
added by our own proxies came from the client and can be forged. :func:`core.security.client_ip`
takes the entry appended by the trusted proxy: ``TRUSTED_PROXY_HOPS=1`` for Heroku's router, ``2``
behind Cloudflare → Heroku. Library defaults would trust the left-most entry instead, which lets an
attacker present a new IP on every attempt and never be locked out.

Webhooks
--------

.. list-table::
   :header-rows: 1
   :widths: 25 75

   * - Endpoint
     - Protection
   * - ``/asaas/webhook/``
     - ``asaas-access-token`` header compared in constant time with ``ASAAS_WEBHOOK_TOKEN``; every
       call is refused if the token isn't configured. Events are stored and processed only once.
   * - ``/telegram/webhook/``
     - ``X-Telegram-Bot-Api-Secret-Token`` header compared with ``TELEGRAM_WEBHOOK_SECRET``; only
       allow-listed chat IDs get answers; data-changing actions need a confirmation tap.

Untrusted content
-----------------

* **AI-generated and uploaded HTML** is served with ``Content-Security-Policy: sandbox`` (no
  scripts, forms or network access) and shown in sandboxed iframes. ``<script>`` tags are also
  stripped from AI output.
* **Contract templates** render in a Jinja2 sandbox with autoescaping.
* **AI Markdown** (market analysis) is sanitised with ``bleach`` to plain formatting tags.
* **Uploads** are limited to known extensions and ``MAX_CONTRACT_UPLOAD_MB``. Files are served
  only through authenticated views, never from a public media URL.

Secrets
-------

All keys live in environment variables (Heroku Config Vars) and never in the repository. ``.env``
is git-ignored.

.. _supabase-rls:

Supabase API exposure
---------------------

Supabase publishes every table in the ``public`` schema through its REST API. Anyone holding the
project's **anon key** can read a table that doesn't have row-level security (RLS) enabled. Django
doesn't use that API, but its tables live in ``public``, including ``auth_user`` (password hashes)
and ``clients_client`` (CPF/CNPJ).

Enable RLS on all public tables **without adding policies**. The API then returns nothing from
them, while Django keeps working because it connects as the tables' owner, which isn't subject to
RLS. Run in the Supabase **SQL Editor**:

.. code-block:: postgresql

   DO $$
   DECLARE t record;
   BEGIN
     FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' LOOP
       EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t.tablename);
     END LOOP;
   END $$;

Run it again after deploys that add tables. To find any table that was missed, open
**Advisors → Security Advisor** in the dashboard; it lists tables with RLS disabled.
