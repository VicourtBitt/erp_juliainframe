Core
====

The ``core`` app holds what the other apps share. It has no business data of its own, apart from
a scratch table used by the keep-alive job.

Responsibilities
----------------

* **Home page** (``/``): this month's income and expenses, overdue receivables, upcoming and
  overdue installments, and the latest receipts.
* **Login required everywhere.** :class:`core.middleware.LoginRequiredMiddleware` redirects
  anonymous users to ``/login/``. The only public paths are the login pages, static files and the
  Asaas and Telegram webhooks.
* **Navigation**: the sidebar menu (``core.context_processors.navigation``). Only the most specific
  matching entry is highlighted.
* **Template tags** (``core.templatetags.brl``): Brazilian currency (``R$ 1.234,56``), Bootstrap
  form widgets, and querystring helpers for pagination.
* **Pagination** (:func:`core.pagination.paginate`): numbered pages and a 10/25/50/100 page-size
  selector. Several tables on one page paginate independently.
* **AI wrapper** (:func:`core.ai.generate_text`): the single entry point to Gemini, with an
  explicit timeout.
* **Background jobs** (:func:`core.background.run_in_background`): run slow work after the
  response is sent.
* **Client IP for login throttling** (:func:`core.security.client_ip`).
* **Management commands**: ``ping_db``, ``import_legacy`` and ``seed_demo``; see :doc:`../operations`.

Model
-----

.. autoclass:: core.models.Heartbeat

Modules
-------

.. automodule:: core.ai
   :members:

.. automodule:: core.background
   :members:

.. automodule:: core.pagination
   :members:

.. automodule:: core.security
   :members:

.. automodule:: core.middleware
   :members:
