Asaas payments
==============

The ``asaas`` app charges sales through `Asaas <https://www.asaas.com>`_ (Pix, boleto or card) and
marks installments paid when the money arrives.

.. note::

   Everything specific to Asaas' API (URLs, the ``access_token`` header, field, status and event
   names) is isolated in ``asaas/client.py`` and ``asaas/constants.py``. These were written without
   access to the Asaas docs and tested against a fake API, so check them against
   https://docs.asaas.com in the sandbox before using a production key.

Flow
----

1. **Charge.** On a sale's page, pick the payment method: Pix, boleto, card, or "customer chooses"
   (``UNDEFINED``, which lets the client pick on Asaas' page).

   * The client is created in Asaas on first use.
   * **One Asaas charge is created per pending installment.** This keeps an exact 1:1 mapping with
     local installments, which an Asaas installment plan wouldn't.
   * Due dates already in the past are sent as today, because Asaas rejects past dates.
2. **Send.** The sale page's **Enviar links de pagamento** panel builds a message with one invoice
   link per open installment, and opens it in WhatsApp (``wa.me``), e-mail (``mailto:``) or copies
   it. Each charge's Pix/boleto page shows the QR code, the Pix copy-and-paste code and the boleto
   line, and can send just that installment.
3. **Webhook.** Asaas calls ``/asaas/webhook/``:

   * The call is authenticated with the ``asaas-access-token`` header.
   * Each event is stored as a ``WebhookEvent`` and processed once, even when Asaas re-sends it.
   * Every authenticated event gets HTTP 200, so Asaas doesn't pause its queue.
4. **Status mirroring** (:func:`asaas.services.apply_payment`):

   * ``RECEIVED``, ``CONFIRMED`` and ``RECEIVED_IN_CASH`` mark the installment paid, using the
     payment date from Asaas.
   * Going from paid to not paid (refund, chargeback) sets it back to pending.
   * A merely pending status never reverts an installment that was marked paid by hand.
   * ``PAYMENT_DELETED`` marks the charge cancelled.
5. **Automatic receipt and notification.** After a confirmed payment, a PDF receipt is generated
   once per installment (``ASAAS_AUTO_RECEIPT``). The issuer comes from ``RECEIPT_PAYEE_*`` or the
   latest receipt. A Telegram "Pagamento recebido" message is also sent.
6. **Reconciliation.** ``python manage.py asaas_sync`` (daily) and the **Sincronizar agora** button
   on ``/asaas/`` re-read every open charge, in case a webhook was missed. A charge that no longer
   exists in Asaas (404) is marked cancelled.

Safeguards
----------

* A sale with open charges can't be deleted or rescheduled until the charges are cancelled.
* Paid charges can't be cancelled from the app; refunds are done in the Asaas panel.
* If a charge was created in Asaas but never saved locally (e.g. a crash right after the API call),
  the webhook recovers it through ``externalReference = installment:<id>``.

Setup
-----

1. Create a sandbox account at sandbox.asaas.com. Generate an API key under **Integrações → Chave
   de API**, then set ``ASAAS_API_KEY`` and ``ASAAS_ENVIRONMENT=sandbox``.
2. Under **Integrações → Webhooks**, add a payments webhook pointing to
   ``https://<app>/asaas/webhook/``. Give it a random token, and set the same value as
   ``ASAAS_WEBHOOK_TOKEN``. The ``/asaas/`` page shows the exact URL.
3. Set ``RECEIPT_PAYEE_NAME``, ``RECEIPT_PAYEE_DOCUMENT`` and ``RECEIPT_LOCATION`` for automatic
   receipts.
4. Schedule ``python manage.py asaas_sync`` daily.

The ``/asaas/`` page shows the connection status and environment, the account balance, the
webhook URL, all charges and the latest webhook events.

Models
------

.. autoclass:: asaas.models.AsaasCharge
   :members: is_active, is_open, is_paid, status_label

.. autoclass:: asaas.models.WebhookEvent

Services
--------

.. automodule:: asaas.services
   :members: ensure_customer, chargeable_installments, charge_installments, cancel_charge,
             apply_payment, process_webhook, record_and_process_webhook, sync_open_charges,
             get_balance, auto_receipt

.. automodule:: asaas.sharing
   :members: shareable_charges, payment_message, whatsapp_phone, share_context

.. autoclass:: asaas.client.AsaasClient
   :members:
