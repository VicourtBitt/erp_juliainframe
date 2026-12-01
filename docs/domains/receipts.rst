Receipts
========

The ``receipts`` app issues payment receipts ("recibos") as PDFs.

* A receipt has a **payer** (contratante), a **payee** (contratado, the business itself), a date
  and city, and one or more **items**. The total is the sum of the items.
* The PDF is drawn with ReportLab (``receipts.pdf``) and stored as a file. Editing a receipt
  regenerates it. Long item lists continue on extra pages, and the long-form date is written in
  Portuguese without depending on the server's locale.
* The receipt number has the form ``<year>-<id>``, e.g. ``2026-00012``.
* When creating a receipt, the payee fields are prefilled from the previous receipt.
* **Automatic receipts**: when Asaas confirms a payment, a receipt is created for that installment
  (see :doc:`asaas`). Those receipts are linked to the installment, so each installment gets at
  most one.

Pages: ``/recibos/`` lists receipts with filters by payer and payee and a text search. Each
receipt has a detail page with an embedded PDF preview, plus download, edit and delete.

Models
------

.. autoclass:: receipts.models.Receipt

.. autoclass:: receipts.models.ReceiptItem

PDF rendering
-------------

.. autofunction:: receipts.pdf.render_receipt_pdf
