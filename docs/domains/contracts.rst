Contracts
=========

The ``contracts`` app covers the contract lifecycle: drafting with AI, filling in the details,
exporting, archiving signed files and sending them for e-signature.

AI contract creator
-------------------

1. On ``/contratos/criador/`` you describe the contract, or load a **template**
   (``?template=<id>`` prefills the text). The two photography templates from the Streamlit app
   are created by a data migration.
2. On submit, a ``GeneratedContract`` is saved with status ``generating``, and the Gemini call
   runs in the background (:func:`contracts.tasks.generate_contract`). The browser is sent
   straight to the draft page, which polls ``/contratos/gerados/<id>/status/`` every 3 s. This
   keeps the request under Heroku's 30-second limit.
3. The model must answer with three code blocks: the contract as HTML, the title as plain text,
   and the Jinja variable list as JSON. The prompt is in ``contracts/prompts.py``. Values it
   doesn't know become Jinja placeholders such as ``{{ client_name }}``.
4. When the draft is **ready**, the page shows one input per variable. **The template itself is
   the source of truth** for which variables exist: the JSON list from the model is only a fallback
   when the HTML can't be parsed.
5. **Processar e finalizar** renders the final HTML. Downloads are available as PDF (WeasyPrint),
   DOCX (htmldocx) and HTML, and the contract can be filed in the archive as a PDF.

The draft can also end up in two other states:

* **Failed**: an AI error, a timeout (``AI_BACKGROUND_TIMEOUT_SECONDS``), invalid output or an
  unexpected error marks the draft ``failed``. The page shows the error and a **Tentar novamente**
  (retry) button.
* **Interrupted**: a draft still ``generating`` long after the AI timeout means the job was killed,
  typically by a dyno restart. It is marked failed automatically.

Safety
~~~~~~

* Templates render in a **Jinja2 sandbox** with autoescaping, so a filled-in value can't inject
  HTML.
* ``<script>`` tags are stripped from AI output and from HTML edits.
* Previews are served with ``Content-Security-Policy: sandbox``, which blocks scripts, forms and
  network access.

Templates and archive
---------------------

* ``/contratos/modelos/``: reusable base texts (title, category, content). They're loaded into the
  creator.
* ``/contratos/arquivo/``: the archive of signed or executed contracts.

  * Uploads: PDF, DOCX, HTML, TXT, PNG and JPG, up to ``MAX_CONTRACT_UPLOAD_MB``.
  * Filters by type and contractor, plus a total value.
  * Inline preview for PDF, HTML (sandboxed), text and images; DOCX is download-only.
* ``/contratos/assinaturas/``: Autentique and ZapSign embedded in tabs, an "open in a new tab"
  fallback, and the latest archived PDFs.

Models
------

.. autoclass:: contracts.models.ContractTemplate

.. autoclass:: contracts.models.GeneratedContract
   :members: is_ready, is_stuck, is_final, missing_fields

.. autoclass:: contracts.models.Contract

Rendering and generation
------------------------

.. automodule:: contracts.rendering
   :members: extract_canvases, template_variables, merge_fields, render_contract, strip_scripts

.. automodule:: contracts.tasks
   :members: generate_contract

.. automodule:: contracts.exporters
   :members:
