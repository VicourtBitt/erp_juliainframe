import json
import shutil
import tempfile
from datetime import date
from decimal import Decimal
from itertools import count
from unittest import mock

import requests
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from asaas import services
from asaas.client import AsaasClient, AsaasError, AsaasNotConfigured
from asaas.models import AsaasCharge, WebhookEvent
from clients.models import Client
from finance.models import Category, EntryType, Installment, Transaction
from receipts.models import Receipt

MEDIA = tempfile.mkdtemp()
TODAY = date(2026, 11, 29)


class FakeAsaas:
    """In-memory stand-in for AsaasClient."""

    def __init__(self):
        self.ids = count(1)
        self.customers, self.payments = {}, {}
        self.fail_on_payment = set()

    def create_customer(self, payload):
        cid = f"cus_{next(self.ids):06d}"
        self.customers[cid] = payload
        return {"id": cid, **payload}

    def create_payment(self, payload):
        if payload["description"].endswith(tuple(self.fail_on_payment)):
            raise AsaasError("Asaas recusou a operação (400): valor inválido", status=400)
        pid = f"pay_{next(self.ids):06d}"
        self.payments[pid] = {
            "id": pid, "status": "PENDING", "invoiceUrl": f"https://sandbox.asaas.com/i/{pid}",
            "bankSlipUrl": "", **payload,
        }
        return self.payments[pid]

    def get_payment(self, pid):
        if pid not in self.payments:
            raise AsaasError("not found", status=404)
        return self.payments[pid]

    def delete_payment(self, pid):
        self.payments.pop(pid)
        return {"deleted": True, "id": pid}

    def get_pix_qr_code(self, pid):
        return {"encodedImage": "iVBORw0KGgo=", "payload": "00020126PIXPAYLOAD", "expirationDate": "2026-12-31 23:59:59"}

    def get_identification_field(self, pid):
        return {"identificationField": "23793.38128 60000.000003 00000.000400 1 99990000010000"}

    def get_balance(self):
        return {"balance": 1234.56}


@override_settings(
    ASAAS_API_KEY="test-key", ASAAS_WEBHOOK_TOKEN="secret-token", ASAAS_AUTO_RECEIPT=True, MEDIA_ROOT=MEDIA,
    RECEIPT_PAYEE_NAME="Ju Fotografia ME", RECEIPT_PAYEE_DOCUMENT="11.222.333/0001-81", RECEIPT_LOCATION="Porto Alegre - RS",
)
class AsaasTestCase(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.fake = FakeAsaas()
        for target in ("asaas.services.AsaasClient", "asaas.views.AsaasClient"):
            patcher = mock.patch(target, return_value=self.fake)
            patcher.start()
            self.addCleanup(patcher.stop)
        today = mock.patch("django.utils.timezone.localdate", return_value=TODAY)
        today.start()
        self.addCleanup(today.stop)
        self.user = get_user_model().objects.create_user("ju", password="pw")
        self.client.force_login(self.user)
        self.customer = Client.objects.create(name="Ana Souza", document="52998224725", email="ana@example.com")
        self.sale_cat = Category.objects.create(name="Ensaio", type=EntryType.SALE)
        self.tx = Transaction.create_with_installments(
            description="Casamento", category=self.sale_cat, total_amount=Decimal("900.00"),
            transaction_date=date(2026, 11, 10), installments_count=3, client=self.customer,
        )

    def charge_all(self, billing="PIX"):
        return self.client.post(reverse("asaas:charge_create", args=[self.tx.pk]), {"billing_type": billing})

    def webhook(self, payload, token="secret-token"):
        return self.client.post(reverse("asaas:webhook"), data=json.dumps(payload), content_type="application/json",
                                HTTP_ASAAS_ACCESS_TOKEN=token)


class ChargeCreationTests(AsaasTestCase):
    def test_creates_customer_once_and_one_charge_per_pending_installment(self):
        self.tx.installments.get(number=3).mark_paid()
        self.charge_all()
        self.customer.refresh_from_db()
        self.assertTrue(self.customer.asaas_customer_id.startswith("cus_"))
        self.assertEqual(len(self.fake.customers), 1)
        self.assertEqual(self.fake.customers[self.customer.asaas_customer_id]["cpfCnpj"], "52998224725")
        charges = AsaasCharge.objects.order_by("installment__number")
        self.assertEqual(charges.count(), 2)
        first = self.fake.payments[charges[0].asaas_id]
        # Installment 1 was due 2026-11-10 (past): charged for today instead.
        self.assertEqual(first["dueDate"], "2026-11-29")
        self.assertEqual(first["value"], 300.0)
        self.assertEqual(first["billingType"], "PIX")
        self.assertEqual(first["externalReference"], f"installment:{charges[0].installment_id}")
        self.assertEqual(self.fake.payments[charges[1].asaas_id]["dueDate"], "2026-12-10")
        # Second click does nothing new; customer is reused.
        self.charge_all()
        self.assertEqual(AsaasCharge.objects.count(), 2)
        self.assertEqual(len(self.fake.customers), 1)

    def test_requires_client_and_valid_billing_type(self):
        self.tx.client = None
        self.tx.save()
        response = self.charge_all()
        self.assertFalse(AsaasCharge.objects.exists())
        self.assertIn("cliente", list(response.wsgi_request._messages)[0].message)
        self.tx.client = self.customer
        self.tx.save()
        self.charge_all(billing="BITCOIN")
        self.assertFalse(AsaasCharge.objects.exists())

    def test_partial_failure_keeps_created_charges(self):
        self.fake.fail_on_payment = {"parcela 2/3"}
        self.charge_all()
        self.assertEqual(AsaasCharge.objects.count(), 2)
        self.assertFalse(AsaasCharge.objects.filter(installment__number=2).exists())

    def test_detail_page_shows_charges(self):
        self.charge_all("UNDEFINED")
        response = self.client.get(reverse("finance:transaction_detail", args=[self.tx.pk]))
        self.assertContains(response, "Aguardando pagamento")
        self.assertContains(response, "Pix/boleto")

    def test_payment_info_page(self):
        self.charge_all("UNDEFINED")
        charge = AsaasCharge.objects.first()
        response = self.client.get(reverse("asaas:charge_info", args=[charge.pk]))
        self.assertContains(response, "00020126PIXPAYLOAD")
        self.assertContains(response, "23793.38128")

    def test_cancel_charge_allows_recharging(self):
        self.charge_all()
        charge = AsaasCharge.objects.get(installment__number=1)
        self.client.post(reverse("asaas:charge_cancel", args=[charge.pk]))
        charge.refresh_from_db()
        self.assertEqual(charge.status, "DELETED")
        self.assertNotIn(charge.asaas_id, self.fake.payments)
        self.charge_all()
        self.assertEqual(AsaasCharge.objects.filter(installment__number=1).count(), 2)


class PaymentStatusTests(AsaasTestCase):
    def setUp(self):
        super().setUp()
        self.charge_all()
        self.charge = AsaasCharge.objects.get(installment__number=1)

    def test_received_marks_paid_and_issues_receipt_once(self):
        payment = {**self.fake.payments[self.charge.asaas_id], "status": "RECEIVED", "paymentDate": "2026-11-28"}
        with self.captureOnCommitCallbacks(execute=True):
            services.apply_payment(self.charge, payment)
        inst = Installment.objects.get(pk=self.charge.installment_id)
        self.assertEqual((inst.status, inst.payment_date), ("paid", date(2026, 11, 28)))
        receipt = Receipt.objects.get()
        self.assertEqual(receipt.installment, inst)
        self.assertEqual(receipt.payer_name, "Ana Souza")
        self.assertEqual(receipt.payer_document, "529.982.247-25")
        self.assertEqual(receipt.total, Decimal("300.00"))
        self.assertIn("parcela 1/3", receipt.items.get().description)
        self.assertTrue(receipt.pdf)
        # Re-applying (duplicate webhook / sync) does not create another receipt.
        with self.captureOnCommitCallbacks(execute=True):
            services.apply_payment(self.charge, {**payment, "status": "CONFIRMED"})
        self.assertEqual(Receipt.objects.count(), 1)

    @override_settings(ASAAS_AUTO_RECEIPT=False)
    def test_auto_receipt_can_be_disabled(self):
        with self.captureOnCommitCallbacks(execute=True):
            services.apply_payment(self.charge, {"status": "RECEIVED"})
        self.assertFalse(Receipt.objects.exists())

    @override_settings(RECEIPT_PAYEE_NAME="", RECEIPT_PAYEE_DOCUMENT="", RECEIPT_LOCATION="")
    def test_receipt_skipped_without_payee_data(self):
        with self.captureOnCommitCallbacks(execute=True):
            services.apply_payment(self.charge, {"status": "RECEIVED"})
        self.assertEqual(Installment.objects.get(pk=self.charge.installment_id).status, "paid")
        self.assertFalse(Receipt.objects.exists())

    def test_refund_reverts_installment(self):
        services.apply_payment(self.charge, {"status": "RECEIVED"})
        services.apply_payment(self.charge, {"status": "REFUNDED"})
        self.assertEqual(Installment.objects.get(pk=self.charge.installment_id).status, "pending")

    def test_manual_payment_not_reverted_by_pending_status(self):
        inst = self.charge.installment
        inst.mark_paid()
        services.apply_payment(self.charge, {"status": "PENDING"})
        inst.refresh_from_db()
        self.assertEqual(inst.status, "paid")

    def test_sync_updates_and_handles_deleted(self):
        self.fake.payments[self.charge.asaas_id]["status"] = "CONFIRMED"
        other = AsaasCharge.objects.get(installment__number=2)
        del self.fake.payments[other.asaas_id]  # removed on the Asaas side -> 404
        stats = services.sync_open_charges()
        self.assertEqual(stats["updated"], 2)
        self.charge.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual((self.charge.status, other.status), ("CONFIRMED", "DELETED"))
        self.assertEqual(self.charge.installment.status, "paid")

    def test_sync_command_and_button(self):
        self.fake.payments[self.charge.asaas_id]["status"] = "RECEIVED"
        from django.core.management import call_command
        from io import StringIO
        out = StringIO()
        call_command("asaas_sync", stdout=out)
        self.assertIn("1 atualizada", out.getvalue())
        response = self.client.post(reverse("asaas:sync"), follow=True)
        self.assertContains(response, "verificada")

    def test_delete_and_reschedule_blocked_with_open_charges(self):
        self.client.post(reverse("finance:transaction_delete", args=[self.tx.pk]))
        self.assertTrue(Transaction.objects.filter(pk=self.tx.pk).exists())
        response = self.client.post(reverse("finance:transaction_edit", args=[self.tx.pk]), {
            "description": "Casamento", "client": self.customer.pk, "category": self.sale_cat.pk,
            "total_amount": "1200.00", "transaction_date": "2026-11-10", "installments_count": "3",
        })
        self.assertContains(response, "cobranças no Asaas")

    def test_delete_allowed_after_cancelling(self):
        for c in AsaasCharge.objects.all():
            services.cancel_charge(c)
        self.client.post(reverse("finance:transaction_delete", args=[self.tx.pk]))
        self.assertFalse(Transaction.objects.filter(pk=self.tx.pk).exists())
        self.assertFalse(AsaasCharge.objects.exists())

    def test_cannot_cancel_paid_charge(self):
        services.apply_payment(self.charge, {"status": "RECEIVED"})
        with self.assertRaises(AsaasError):
            services.cancel_charge(self.charge)


class WebhookTests(AsaasTestCase):
    def setUp(self):
        super().setUp()
        self.charge_all()
        self.charge = AsaasCharge.objects.get(installment__number=1)
        self.payload = {
            "id": "evt_0001", "event": "PAYMENT_RECEIVED", "dateCreated": "2026-11-29 10:00:00",
            "payment": {**self.fake.payments[self.charge.asaas_id], "status": "RECEIVED", "paymentDate": "2026-11-29"},
        }

    def test_requires_token(self):
        self.assertEqual(self.webhook(self.payload, token="wrong").status_code, 403)
        self.assertEqual(self.webhook(self.payload, token="").status_code, 403)
        with override_settings(ASAAS_WEBHOOK_TOKEN=""):
            self.assertEqual(self.webhook(self.payload).status_code, 403)
        self.assertFalse(WebhookEvent.objects.exists())

    def test_is_public_but_post_only(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("asaas:webhook")).status_code, 405)
        response = self.client.post(reverse("asaas:webhook"), data="not json", content_type="application/json",
                                    HTTP_ASAAS_ACCESS_TOKEN="secret-token")
        self.assertEqual(response.status_code, 400)

    def test_received_event_marks_paid_and_is_idempotent(self):
        self.client.logout()
        with self.captureOnCommitCallbacks(execute=True):
            response = self.webhook(self.payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"received": True, "duplicate": False, "error": False})
        self.assertEqual(Installment.objects.get(pk=self.charge.installment_id).status, "paid")
        self.assertEqual(Receipt.objects.count(), 1)
        event = WebhookEvent.objects.get()
        self.assertIsNotNone(event.processed_at)
        response = self.webhook(self.payload)
        self.assertTrue(response.json()["duplicate"])
        self.assertEqual(WebhookEvent.objects.count(), 1)
        self.assertEqual(Receipt.objects.count(), 1)

    def test_deleted_event(self):
        self.webhook({**self.payload, "id": "evt_del", "event": "PAYMENT_DELETED",
                      "payment": {**self.payload["payment"], "status": "PENDING", "deleted": True}})
        self.charge.refresh_from_db()
        self.assertEqual(self.charge.status, "DELETED")

    def test_unknown_payment_is_acknowledged(self):
        response = self.webhook({"id": "evt_x", "event": "PAYMENT_CREATED", "payment": {"id": "pay_other"}})
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(WebhookEvent.objects.get(event_id="evt_x").processed_at)

    def test_recovers_charge_by_external_reference(self):
        inst = Installment.objects.get(pk=self.charge.installment_id)
        self.charge.delete()  # as if we crashed before saving it
        self.webhook({**self.payload, "id": "evt_ref"})
        charge = AsaasCharge.objects.get(asaas_id=self.payload["payment"]["id"])
        self.assertEqual(charge.installment, inst)
        self.assertEqual(Installment.objects.get(pk=inst.pk).status, "paid")

    def test_processing_error_is_recorded_and_retried(self):
        with mock.patch("asaas.services.process_webhook", side_effect=RuntimeError("boom")):
            response = self.webhook(self.payload)
        self.assertEqual(response.status_code, 200)
        event = WebhookEvent.objects.get()
        self.assertEqual((event.error, event.processed_at), ("boom", None))
        # Asaas retries the same event id: it's processed this time.
        self.assertFalse(self.webhook(self.payload).json()["duplicate"])
        event.refresh_from_db()
        self.assertIsNotNone(event.processed_at)


class OverviewTests(AsaasTestCase):
    def test_overview_shows_balance_and_webhook_url(self):
        response = self.client.get(reverse("asaas:overview"))
        self.assertContains(response, "R$ 1.234,56")
        self.assertContains(response, "/asaas/webhook/")

    @override_settings(ASAAS_API_KEY="")
    def test_overview_without_configuration(self):
        response = self.client.get(reverse("asaas:overview"))
        self.assertContains(response, "Não configurada")


class HttpClientTests(TestCase):
    def make(self, status=200, body=None, exc=None):
        session = mock.Mock()
        if exc:
            session.request.side_effect = exc
        else:
            resp = mock.Mock(status_code=status, reason="Bad Request", content=b"x")
            resp.json.return_value = body or {}
            session.request.return_value = resp
        return AsaasClient(api_key="k", base_url="https://api-sandbox.asaas.com/v3/", session=session), session

    def test_request_format(self):
        api, session = self.make(body={"id": "pay_1"})
        self.assertEqual(api.create_payment({"value": 10}), {"id": "pay_1"})
        method, url = session.request.call_args.args
        kwargs = session.request.call_args.kwargs
        self.assertEqual((method, url), ("POST", "https://api-sandbox.asaas.com/v3/payments"))
        self.assertEqual(kwargs["headers"]["access_token"], "k")
        self.assertIn("User-Agent", kwargs["headers"])
        self.assertEqual(kwargs["json"], {"value": 10})

    def test_error_body_is_surfaced(self):
        api, _ = self.make(400, {"errors": [{"code": "invalid_value", "description": "Valor inválido"}]})
        with self.assertRaisesMessage(AsaasError, "Valor inválido") as ctx:
            api.get_payment("pay_1")
        self.assertEqual(ctx.exception.status, 400)

    def test_network_error(self):
        api, _ = self.make(exc=requests.ConnectionError("down"))
        with self.assertRaisesMessage(AsaasError, "Falha de comunicação"):
            api.get_balance()

    @override_settings(ASAAS_API_KEY="")
    def test_not_configured(self):
        with self.assertRaises(AsaasNotConfigured):
            AsaasClient()
