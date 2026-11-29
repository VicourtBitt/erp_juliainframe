import json
import shutil
import tempfile
from datetime import date
from decimal import Decimal
from io import StringIO
from unittest import mock

import requests
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse

from asaas.models import AsaasCharge
from clients.models import Client
from finance.models import Category, EntryType, Installment, Transaction
from telegram_bot import handlers
from telegram_bot.api import TelegramClient, TelegramError

TODAY = date(2026, 11, 29)
OWNER = 111
MEDIA = tempfile.mkdtemp()


class FakeTelegram:
    def __init__(self, *args, **kwargs):
        self.sent, self.answered, self.calls = [], [], []

    def send_message(self, chat_id, text, reply_markup=None, parse_mode="HTML"):
        self.sent.append({"chat_id": chat_id, "text": text, "markup": reply_markup, "parse_mode": parse_mode})

    def answer_callback_query(self, callback_query_id, text=None):
        self.answered.append(callback_query_id)

    def set_webhook(self, url, secret_token):
        self.calls.append(("set_webhook", url, secret_token))

    def set_my_commands(self, commands):
        self.calls.append(("set_my_commands", len(commands)))

    def get_webhook_info(self):
        return {"url": "https://x/telegram/webhook/", "pending_update_count": 0}

    def delete_webhook(self):
        self.calls.append(("delete_webhook",))


@override_settings(TELEGRAM_BOT_TOKEN="123:abc", TELEGRAM_WEBHOOK_SECRET="tg-secret",
                   TELEGRAM_ALLOWED_CHAT_IDS=[OWNER], MEDIA_ROOT=MEDIA)
class BotTestCase(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.fake = FakeTelegram()
        for target in ("telegram_bot.views.TelegramClient", "telegram_bot.notify.TelegramClient"):
            patcher = mock.patch(target, return_value=self.fake)
            patcher.start()
            self.addCleanup(patcher.stop)
        today = mock.patch("django.utils.timezone.localdate", return_value=TODAY)
        today.start()
        self.addCleanup(today.stop)
        self.ana = Client.objects.create(name="Ana Souza", document="52998224725", phone="(51) 99999-8888")
        sale = Category.objects.create(name="Ensaio", type=EntryType.SALE)
        rent = Category.objects.create(name="Aluguel", type=EntryType.EXPENSE)
        # Sale: 3x R$ 300 due 10/11 (overdue), 10/12, 10/01.
        self.sale = Transaction.create_with_installments(
            description="Casamento <Ana>", category=sale, total_amount=Decimal("900"),
            transaction_date=date(2026, 11, 10), installments_count=3, client=self.ana)
        # Expense due 29/11 (today).
        self.rent = Transaction.create_with_installments(
            description="Aluguel estúdio", category=rent, total_amount=Decimal("500"),
            transaction_date=date(2026, 11, 29), installments_count=1)

    def send(self, text=None, callback=None, chat=OWNER, secret="tg-secret"):
        if callback is not None:
            update = {"update_id": 1, "callback_query": {"id": "cb1", "data": callback,
                                                         "message": {"chat": {"id": chat}}}}
        else:
            update = {"update_id": 1, "message": {"chat": {"id": chat}, "text": text}}
        return self.client.post(reverse("telegram_bot:webhook"), data=json.dumps(update),
                                content_type="application/json", HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN=secret)

    @property
    def last(self):
        return self.fake.sent[-1]

    def buttons(self):
        markup = self.last["markup"] or {"inline_keyboard": []}
        return [b for row in markup["inline_keyboard"] for b in row]


class WebhookSecurityTests(BotTestCase):
    def test_secret_required(self):
        self.assertEqual(self.send("/ajuda", secret="nope").status_code, 403)
        self.assertEqual(self.send("/ajuda", secret="").status_code, 403)
        with override_settings(TELEGRAM_WEBHOOK_SECRET=""):
            self.assertEqual(self.send("/ajuda").status_code, 403)
        self.assertEqual(self.fake.sent, [])

    def test_public_post_only_and_bad_json(self):
        self.assertEqual(self.client.get(reverse("telegram_bot:webhook")).status_code, 405)
        response = self.client.post(reverse("telegram_bot:webhook"), data="x", content_type="application/json",
                                    HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN="tg-secret")
        self.assertEqual(response.status_code, 400)

    def test_strangers_are_ignored(self):
        self.assertEqual(self.send("/pendentes", chat=999).status_code, 200)
        self.assertEqual(self.fake.sent, [])
        self.send(callback=f"payok:{self.rent.installments.get().pk}", chat=999)
        self.assertEqual(self.rent.installments.get().status, "pending")

    @override_settings(TELEGRAM_ALLOWED_CHAT_IDS=[])
    def test_setup_mode_reveals_only_the_chat_id(self):
        self.send("/pendentes", chat=4242)
        self.assertIn("<code>4242</code>", self.last["text"])
        self.assertNotIn("Casamento", self.last["text"])

    def test_handler_crash_still_returns_200(self):
        with mock.patch("telegram_bot.views.handle_text", side_effect=RuntimeError("bug")):
            self.assertEqual(self.send("/pendentes").status_code, 200)


class CommandTests(BotTestCase):
    def test_help_and_unknown(self):
        self.send("/start")
        self.assertIn("/pendentes", self.last["text"])
        self.send("/xyz")
        self.assertIn("Comando desconhecido", self.last["text"])
        self.send("oi")
        self.assertIn("/resumo", self.last["text"])

    def test_pendentes_lists_month_with_pay_buttons(self):
        self.send("/pendentes@JuContractBot")
        text = self.last["text"]
        self.assertIn("Pendentes de 11/2026", text)
        self.assertIn("💰 A receber</b> — R$ 300,00", text)
        self.assertIn("1. 10/11 · Casamento &lt;Ana&gt; (1/3) · Ana Souza · <b>R$ 300,00</b> ⚠️", text)
        self.assertIn("💸 A pagar</b> — R$ 500,00", text)
        self.assertIn("2. 29/11 · Aluguel estúdio", text)
        self.assertNotIn("10/12", text)  # next month is not listed
        self.assertEqual([b["text"] for b in self.buttons()], ["✅ #1", "✅ #2"])

    def test_atrasados_and_semana(self):
        self.send("/atrasados")
        self.assertIn("Casamento", self.last["text"])
        self.assertNotIn("Aluguel", self.last["text"])
        self.send("/semana")
        self.assertIn("Aluguel estúdio", self.last["text"])
        self.assertNotIn("Casamento", self.last["text"])

    def test_empty_month(self):
        Installment.objects.update(status="paid", payment_date=TODAY)
        self.send("/pendentes")
        self.assertIn("Nada pendente neste mês", self.last["text"])
        self.assertIsNone(self.last["markup"])

    def test_resumo(self):
        self.sale.installments.get(number=1).mark_paid(TODAY)
        self.send("/resumo")
        text = self.last["text"]
        self.assertIn("Entradas previstas: <b>R$ 300,00</b>", text)
        self.assertIn("Já recebido no mês: <b>R$ 300,00</b>", text)
        self.assertIn("Saídas previstas: <b>R$ 500,00</b>", text)

    def test_saldo(self):
        with override_settings(ASAAS_API_KEY=""):
            self.send("/saldo")
        self.assertIn("não está configurada", self.last["text"])
        with override_settings(ASAAS_API_KEY="k"), mock.patch("asaas.services.get_balance", return_value=Decimal("1500.5")):
            self.send("/saldo")
        self.assertIn("R$ 1.500,50", self.last["text"])

    def test_cliente(self):
        self.send("/cliente")
        self.assertIn("Use: /cliente", self.last["text"])
        self.send("/cliente zzz")
        self.assertIn("Nenhum cliente", self.last["text"])
        Client.objects.create(name="Ana Lima", document="11222333000181")
        self.send("/cliente ana")
        self.assertIn("Encontrei 2 clientes", self.last["text"])
        self.send("/cliente 529.982")
        self.assertIn("Ana Souza", self.last["text"])
        self.assertEqual(len([b for b in self.buttons() if b["text"].startswith("✅")]), 3)

    def test_cliente_offers_links_for_sales_with_open_charges(self):
        inst = self.sale.installments.get(number=2)
        AsaasCharge.objects.create(installment=inst, asaas_id="pay_1", billing_type="PIX", status="PENDING",
                                   value=inst.amount, due_date=inst.due_date, invoice_url="https://asaas/i/1")
        self.send("/cliente Ana Souza")
        link_buttons = [b for b in self.buttons() if b["callback_data"].startswith("links:")]
        self.assertEqual(link_buttons[0]["callback_data"], f"links:{self.sale.pk}")
        self.send(callback=f"links:{self.sale.pk}")
        self.assertIn("https://asaas/i/1", self.last["text"])
        self.assertIsNone(self.last["parse_mode"])  # plain text, ready to forward


class CallbackTests(BotTestCase):
    def test_pay_needs_confirmation(self):
        inst = self.rent.installments.get()
        self.send(callback=f"pay:{inst.pk}")
        self.assertIn("Marcar como paga hoje?", self.last["text"])
        self.assertEqual([b["callback_data"] for b in self.buttons()], [f"payok:{inst.pk}", "cancel"])
        inst.refresh_from_db()
        self.assertEqual(inst.status, "pending")
        self.assertEqual(self.fake.answered, ["cb1"])

        self.send(callback=f"payok:{inst.pk}")
        inst.refresh_from_db()
        self.assertEqual((inst.status, inst.payment_date), ("paid", TODAY))
        self.assertIn("marcada como paga", self.last["text"])
        self.send(callback=f"payok:{inst.pk}")
        self.assertIn("já está paga", self.last["text"])

    def test_sale_wording_and_open_charge_warning(self):
        inst = self.sale.installments.get(number=1)
        AsaasCharge.objects.create(installment=inst, asaas_id="pay_9", billing_type="PIX", status="OVERDUE",
                                   value=inst.amount, due_date=inst.due_date)
        self.send(callback=f"payok:{inst.pk}")
        self.assertIn("marcada como recebida", self.last["text"])
        self.assertIn("cobrança em aberto no Asaas", self.last["text"])

    def test_cancel_and_invalid(self):
        self.send(callback="cancel")
        self.assertIn("Nada foi alterado", self.last["text"])
        self.send(callback="pay:abc")
        self.assertIn("inválida", self.last["text"])
        self.send(callback="pay:999999")
        self.assertIn("não existe", self.last["text"])
        self.send(callback="links:999999")
        self.assertIn("Não há cobranças", self.last["text"])


class NotificationTests(BotTestCase):
    def test_asaas_payment_notifies_owner(self):
        from asaas.services import apply_payment

        inst = self.sale.installments.get(number=2)
        charge = AsaasCharge.objects.create(installment=inst, asaas_id="pay_2", billing_type="PIX", status="PENDING",
                                            value=inst.amount, due_date=inst.due_date)
        with override_settings(ASAAS_AUTO_RECEIPT=False), self.captureOnCommitCallbacks(execute=True):
            apply_payment(charge, {"status": "RECEIVED"})
        self.assertEqual(self.last["chat_id"], OWNER)
        self.assertIn("Pagamento recebido", self.last["text"])
        self.assertIn("Ana Souza – Casamento &lt;Ana&gt; – parcela 2/3", self.last["text"])

    def test_notification_failure_does_not_break_payment(self):
        from asaas.services import apply_payment

        inst = self.sale.installments.get(number=2)
        charge = AsaasCharge.objects.create(installment=inst, asaas_id="pay_3", billing_type="PIX", status="PENDING",
                                            value=inst.amount, due_date=inst.due_date)
        self.fake.send_message = mock.Mock(side_effect=TelegramError("down"))
        with override_settings(ASAAS_AUTO_RECEIPT=False), self.captureOnCommitCallbacks(execute=True):
            apply_payment(charge, {"status": "RECEIVED"})
        self.assertEqual(Installment.objects.get(pk=inst.pk).status, "paid")

    def test_digest(self):
        out = StringIO()
        call_command("telegram_digest", stdout=out)
        text = self.last["text"]
        self.assertIn("Resumo de 29/11/2026", text)
        self.assertIn("Vence hoje – a pagar", text)
        self.assertIn("Vencidas – a receber", text)
        Installment.objects.update(status="paid", payment_date=TODAY)
        sent = len(self.fake.sent)
        call_command("telegram_digest", stdout=out)
        self.assertEqual(len(self.fake.sent), sent)  # nothing to report -> no message
        call_command("telegram_digest", "--always", stdout=out)
        self.assertIn("Nada vencido", self.last["text"])

    @override_settings(TELEGRAM_BOT_TOKEN="")
    def test_digest_without_configuration(self):
        out = StringIO()
        call_command("telegram_digest", stdout=out)
        self.assertIn("não configurado", out.getvalue())
        self.assertEqual(self.fake.sent, [])


class SetupCommandTests(BotTestCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch("telegram_bot.management.commands.telegram_setup.TelegramClient", return_value=self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_registers_webhook_and_menu(self):
        call_command("telegram_setup", "https://app.example/telegram/webhook/", stdout=StringIO())
        self.assertEqual(self.fake.calls[0], ("set_webhook", "https://app.example/telegram/webhook/", "tg-secret"))
        self.assertEqual(self.fake.calls[1], ("set_my_commands", len(handlers.COMMANDS)))

    def test_validation(self):
        with self.assertRaisesMessage(CommandError, "https"):
            call_command("telegram_setup", "http://insecure/", stdout=StringIO())
        with override_settings(TELEGRAM_WEBHOOK_SECRET=""), self.assertRaisesMessage(CommandError, "SECRET"):
            call_command("telegram_setup", "https://app.example/telegram/webhook/", stdout=StringIO())

    def test_info(self):
        out = StringIO()
        call_command("telegram_setup", "--info", stdout=out)
        self.assertIn("pending_update_count: 0", out.getvalue())


class ApiClientTests(TestCase):
    def test_request_and_errors(self):
        session = mock.Mock()
        session.post.return_value.json.return_value = {"ok": True, "result": {"message_id": 5}}
        api = TelegramClient(token="999:SECRET", session=session)
        self.assertEqual(api.send_message(1, "x" * 5000)["message_id"], 5)
        url = session.post.call_args.args[0]
        payload = session.post.call_args.kwargs["json"]
        self.assertEqual(url, "https://api.telegram.org/bot999:SECRET/sendMessage")
        self.assertLessEqual(len(payload["text"]), 4096)
        self.assertNotIn("reply_markup", payload)

        session.post.return_value.json.return_value = {"ok": False, "description": "Bad Request: chat not found"}
        with self.assertRaisesMessage(TelegramError, "chat not found"):
            api.send_message(1, "x")

        session.post.side_effect = requests.ConnectionError("https://api.telegram.org/bot999:SECRET/sendMessage")
        with self.assertRaises(TelegramError) as ctx:
            api.send_message(1, "x")
        self.assertNotIn("SECRET", str(ctx.exception))  # token never leaks into errors/logs
