Local development
=================

Requirements
------------

* Python 3.13
* For PDF export of contracts (WeasyPrint), the Pango libraries:

  * Debian/Ubuntu: ``sudo apt install libpango-1.0-0 libpangoft2-1.0-0``
  * macOS: ``brew install pango``

Installation
------------

.. code-block:: bash

   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   cp .env.example .env     # DJANGO_DEBUG=1 is already set; add GEMINI_API_KEY to use the AI features
   python manage.py migrate
   python manage.py seed_demo          # optional: sample data and the user demo / demo12345
   python manage.py createsuperuser
   python manage.py runserver

Without ``DATABASE_URL`` the app uses ``db.sqlite3``; uploaded files go to ``media/``. Settings
are read from environment variables and from ``.env`` (see :doc:`configuration`).

.. warning::

   ``seed_demo`` creates a superuser with a known password. Never run it in production.

Running the tests
-----------------

.. code-block:: bash

   python manage.py test

The suite uses fakes for every external service (Gemini, Asaas, Telegram, Yahoo Finance,
Supabase and MongoDB), so it runs offline.

Building this documentation
---------------------------

.. code-block:: bash

   pip install -r docs/requirements.txt
   python -m sphinx -W -b html docs docs/_build/html

Open ``docs/_build/html/index.html``. ``-W`` turns warnings into errors, as in CI. The model field
tables are generated from the code by ``docs/_ext/django_models.py``.
