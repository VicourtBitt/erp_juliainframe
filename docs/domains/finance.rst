Finance
=======

The ``finance`` app is the cash-flow core. Every sale or expense is a **transaction**, split into
one or more monthly **installments**. Dashboards, payment validation, the Asaas integration and the
Telegram bot all work on installments.

Concepts
--------

**Category**
   Labels a transaction. Its **type** decides whether entries are income (``sale``) or expense
   (``expense``). A category's type can't change once it has transactions, and categories in use
   can't be deleted.

**Transaction**
   A sale or an expense. Its type is copied from the category when it's created, so later
   category edits don't rewrite history. A transaction can be linked to a
   :doc:`client <clients>`, which is required to charge it through Asaas.

**Installment**
   One monthly payment of a transaction. When the transaction is created:

   * the total is divided by the number of installments and rounded to cents, and the **last
     installment absorbs the rounding difference**, so the installments always add up to the
     total (e.g. R$ 100 in 3 → 33,33 + 33,33 + 33,34);
   * due dates are monthly from the operation date, clamped to the end of shorter months
     (31/01 → 28/02 → 31/03).

   An installment is stored as ``pending`` or ``paid``. **Overdue is derived**: a pending
   installment whose due date has passed. It is never stored, so it can't go stale.

Rules
-----

* Payments can be undone ("Estornar"), which sets the installment back to pending.
* Editing a transaction's value, date or number of installments **rebuilds the schedule**. This is
  refused while any installment is paid, or while the sale has live Asaas charges.
* Deleting a transaction deletes its installments. It is refused while there are open Asaas
  charges.
* Marking an installment paid by hand while its Asaas charge is still open shows a warning, to
  avoid the client paying twice.

Pages
-----

.. list-table::
   :header-rows: 1
   :widths: 35 65

   * - URL
     - Purpose
   * - ``/financeiro/``
     - Dashboard:

       * new-entry form;
       * period filter (default: two months back to three months ahead);
       * five indicators: income, expenses, result, average sale ticket, overdue total;
       * four charts: cash flow with cumulative balance, paid vs pending, income vs expenses,
         expenses by category;
       * pending receivables and expenses grouped by month, with "pay all for the month".
   * - ``/financeiro/auditoria/``
     - Tabs for transactions, installments (status filter including *overdue*) and per-category
       totals with a chart
   * - ``/financeiro/transacoes/<id>/``
     - Transaction detail: installments, Asaas charges and payment-link sending; edit and delete
   * - ``/financeiro/categorias/``
     - Category management

Models
------

.. autoclass:: finance.models.Category

.. autoclass:: finance.models.Transaction
   :members: create_with_installments, rebuild_installments, paid_amount

.. autoclass:: finance.models.Installment
   :members: is_overdue, display_status, mark_paid, mark_pending

Services
--------

.. automodule:: finance.services
   :members:
