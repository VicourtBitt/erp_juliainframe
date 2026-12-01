Deployment (Heroku + Supabase)
==============================

Production runs on a Heroku web dyno. The database is a Supabase Postgres, and files are stored in
Supabase Storage through its S3-compatible endpoint. Heroku has no free plan: the cheapest dyno
("Eco") costs about US$5/month, and the account needs a card on file.

.. note::

   Dashboard menu names change from time to time; the locations below were accurate when this
   was written.

1. Collect the Supabase values
------------------------------

.. list-table::
   :header-rows: 1
   :widths: 25 45 30

   * - Value
     - Where in Supabase
     - Becomes
   * - Database URL
     - **Connect** button (top of the project) → **Session pooler** URI. Use the database password
       chosen at project creation; reset it in Project Settings → Database.
     - ``DATABASE_URL``, with ``?sslmode=require`` appended
   * - S3 endpoint and region
     - Project Settings → **Storage** → **S3 Connection**
     - ``AWS_S3_ENDPOINT_URL``, ``AWS_S3_REGION_NAME``
   * - S3 access key and secret
     - Same screen → **New access key** (the secret is shown only once)
     - ``AWS_ACCESS_KEY_ID``, ``AWS_SECRET_ACCESS_KEY``
   * - Bucket
     - **Storage** → **New bucket**, private (e.g. ``jucontract-files``)
     - ``AWS_STORAGE_BUCKET_NAME``

.. important::

   Use the **Session pooler**, not the direct ``db.<ref>.supabase.co`` host: the direct host is
   IPv6-only and Heroku can't reach it. Avoid the transaction pooler (port 6543), which doesn't
   suit Django's persistent connections.

The ``AWS_*`` names come from the S3 protocol; no AWS account is involved. Path-style addressing,
which Supabase requires, is selected automatically when ``AWS_S3_ENDPOINT_URL`` is set.

2. Other keys
-------------

* ``DJANGO_SECRET_KEY``: generate one with
  ``python -c "import secrets; print(secrets.token_urlsafe(50))"``.
* ``GEMINI_API_KEY``: Google AI Studio → **Get API key**.
* Asaas and Telegram: optional, see :doc:`domains/asaas` and :doc:`domains/telegram`.

3. Create the Heroku app
------------------------

1. Heroku dashboard → **New** → **Create new app** (United States or Europe region).
2. **Settings → Buildpacks**: add ``heroku-community/apt`` **first**, then ``heroku/python`` below
   it. The apt buildpack installs the Pango libraries listed in ``Aptfile``, which WeasyPrint needs
   to export contracts to PDF.
3. **Settings → Domains**: copy the app's address. New apps get a random suffix, e.g.
   ``myapp-1a2b3c4d.herokuapp.com``.
4. **Settings → Config Vars**: set at least the following. The full list is in
   :doc:`configuration`.

   .. list-table::
      :header-rows: 1
      :widths: 40 60

      * - Key
        - Value
      * - ``DJANGO_SECRET_KEY``
        - the generated key
      * - ``DJANGO_ALLOWED_HOSTS``
        - ``myapp-1a2b3c4d.herokuapp.com``
      * - ``DJANGO_CSRF_TRUSTED_ORIGINS``
        - ``https://myapp-1a2b3c4d.herokuapp.com``
      * - ``DATABASE_URL``
        - the session pooler URI with ``?sslmode=require``
      * - ``AWS_STORAGE_BUCKET_NAME``, ``AWS_ACCESS_KEY_ID``, ``AWS_SECRET_ACCESS_KEY``,
          ``AWS_S3_ENDPOINT_URL``, ``AWS_S3_REGION_NAME``
        - from step 1
      * - ``GEMINI_API_KEY``
        - from step 2

   Don't set ``DJANGO_DEBUG`` in production.

4. Deploy
---------

1. **Deploy** tab → deployment method **GitHub** → select the repository.
2. **Enable Automatic Deploys** from ``main`` (optional), then **Deploy Branch**.
3. During the build, the Python buildpack installs ``requirements.txt`` and runs
   ``collectstatic``. WhiteNoise then serves the static files.
4. The ``release`` line of the ``Procfile`` runs ``python manage.py migrate --noinput`` before the
   new version goes live, so migrations need no manual step.
5. Create the first user: **More → Run console** → ``python manage.py createsuperuser``.

.. code-block:: text
   :caption: Procfile

   release: python manage.py migrate --noinput
   web: gunicorn config.wsgi --log-file -

5. Schedule the daily jobs
--------------------------

**Resources** → add the **Heroku Scheduler** add-on → create daily jobs:

* ``python manage.py ping_db``
* ``python manage.py asaas_sync`` (once Asaas is configured)
* ``python manage.py telegram_digest`` (once the bot is configured). Scheduler times are UTC:
  11:00 UTC is 08:00 in Brasília.

6. Import data from the Streamlit app (once)
--------------------------------------------

See :ref:`legacy-import` in :doc:`operations`.

7. Before real data goes in
---------------------------

* Enable row-level security on the app's tables in Supabase; see :ref:`supabase-rls`.
* Take a backup (``pg_dump``). The Supabase free tier has no point-in-time restore.

Troubleshooting
---------------

.. list-table::
   :header-rows: 1
   :widths: 40 60

   * - Symptom
     - Cause and fix
   * - ``Invalid Python version in .python-version``
     - The file must contain a bare version, e.g. ``3.13`` (no ``python-`` prefix).
   * - Build fails at ``collectstatic`` with ``DJANGO_SECRET_KEY must be set``
     - Set ``DJANGO_SECRET_KEY`` in Config Vars; settings refuse to load without it when DEBUG is off.
   * - Release fails connecting to the database
     - Check ``DATABASE_URL``: it must be the Session pooler URI with ``?sslmode=require``.
   * - ``H12 Request timeout``
     - A request took longer than 30 s. AI contract generation already runs in the background; see
       :doc:`overview`.
   * - Contract PDF export fails with a Pango/WeasyPrint error
     - ``heroku-community/apt`` must be listed *above* ``heroku/python`` in Buildpacks.
   * - Uploaded files disappear after a restart
     - The storage variables aren't set, so files went to the dyno's ephemeral disk.

Documentation site
------------------

This documentation is built and published to GitHub Pages by ``.github/workflows/docs.yml`` on
every push to ``main``. To enable it once: GitHub repository → **Settings → Pages → Build and
deployment → Source: GitHub Actions**.
