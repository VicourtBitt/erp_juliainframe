from urllib.parse import parse_qs, unquote, urlparse

from django.urls import reverse

from asaas import sharing
from asaas.models import AsaasCharge
from asaas.services import cancel_charge

from .test_asaas import AsaasTestCase


class PhoneTests(AsaasTestCase):
    def test_whatsapp_phone(self):
        self.assertEqual(sharing.whatsapp_phone("(51) 99999-8888"), "5551999998888")
        self.assertEqual(sharing.whatsapp_phone("51 3333-4444"), "555133334444")
        self.assertEqual(sharing.whatsapp_phone("+55 51 99999-8888"), "5551999998888")
        self.assertEqual(sharing.whatsapp_phone("051999998888"), "5551999998888")
        self.assertEqual(sharing.whatsapp_phone("123"), "")
        self.assertEqual(sharing.whatsapp_phone(""), "")


class ShareTests(AsaasTestCase):
    def setUp(self):
        super().setUp()
        self.customer.phone = "(51) 99999-8888"
        self.customer.save()
        self.charge_all("UNDEFINED")

    def share(self):
        return sharing.share_context(self.tx, sharing.shareable_charges(self.tx))

    def test_message_lists_one_link_per_open_installment(self):
        share = self.share()
        text = share["text"]
        self.assertTrue(text.startswith("Olá, Ana!"))
        self.assertIn('Seguem os links para pagamento de "Casamento"', text)
        for charge in AsaasCharge.objects.all():
            self.assertIn(charge.invoice_url, text)
        self.assertIn("Parcela 1/3 – R$ 300,00 – vence em 29/11/2026 (Pix, boleto ou cartão)", text)
        self.assertIn("Parcela 3/3 – R$ 300,00 – vence em 10/01/2027", text)
        self.assertEqual(share["count"], 3)

    def test_paid_and_cancelled_charges_are_left_out(self):
        first, second = AsaasCharge.objects.order_by("installment__number")[:2]
        from asaas.services import apply_payment
        apply_payment(first, {"status": "RECEIVED"})
        cancel_charge(second)
        share = self.share()
        self.assertEqual(share["count"], 1)
        self.assertNotIn(first.invoice_url, share["text"])
        self.assertNotIn(second.invoice_url, share["text"])
        self.assertIn('Segue o link para pagamento de "Casamento"', share["text"])

    def test_nothing_to_share(self):
        for charge in AsaasCharge.objects.all():
            cancel_charge(charge)
        self.assertIsNone(self.share())

    def test_whatsapp_and_mailto_urls(self):
        share = self.share()
        wa = urlparse(share["whatsapp_url"])
        self.assertEqual((wa.netloc, wa.path), ("wa.me", "/5551999998888"))
        self.assertEqual(parse_qs(wa.query)["text"][0], share["text"])
        self.assertTrue(share["has_phone"])
        mail = urlparse(share["mailto_url"])
        self.assertEqual((mail.scheme, unquote(mail.path)), ("mailto", "ana@example.com"))
        query = parse_qs(mail.query)
        self.assertEqual(query["subject"][0], "Pagamento – Casamento")
        self.assertEqual(query["body"][0], share["text"])
        # Spaces must be %20 (not '+'), or mail clients show literal plus signs.
        self.assertNotIn("+", mail.query)

    def test_without_phone_or_email(self):
        self.customer.phone = ""
        self.customer.email = ""
        self.customer.save()
        share = self.share()
        self.assertTrue(share["whatsapp_url"].startswith("https://wa.me/?text="))
        self.assertFalse(share["has_phone"])
        self.assertFalse(share["has_email"])

    def test_sale_page_shows_send_panel(self):
        response = self.client.get(reverse("finance:transaction_detail", args=[self.tx.pk]))
        self.assertContains(response, "Enviar links de pagamento")
        self.assertContains(response, "https://wa.me/5551999998888?text=")
        self.assertContains(response, "mailto:ana%40example.com?subject=")

    def test_charge_page_shares_only_that_charge(self):
        charge = AsaasCharge.objects.get(installment__number=2)
        response = self.client.get(reverse("asaas:charge_info", args=[charge.pk]))
        self.assertContains(response, "Enviar link desta parcela")
        text = response.context["share"]["text"]
        self.assertIn(charge.invoice_url, text)
        self.assertNotIn(AsaasCharge.objects.get(installment__number=1).invoice_url, text)
        self.assertIn("Parcela 2/3", text)

    def test_no_panel_without_charges(self):
        for charge in AsaasCharge.objects.all():
            cancel_charge(charge)
        response = self.client.get(reverse("finance:transaction_detail", args=[self.tx.pk]))
        self.assertNotContains(response, "Enviar links de pagamento")
