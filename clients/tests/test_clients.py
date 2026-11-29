from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from clients.models import Client, is_valid_cnpj, is_valid_cpf
from finance.models import Category, EntryType, Transaction

VALID_CPF = "529.982.247-25"
VALID_CNPJ = "11.222.333/0001-81"


class DocumentValidationTests(TestCase):
    def test_cpf_cnpj(self):
        self.assertTrue(is_valid_cpf("52998224725"))
        self.assertFalse(is_valid_cpf("52998224726"))
        self.assertFalse(is_valid_cpf("11111111111"))
        self.assertTrue(is_valid_cnpj("11222333000181"))
        self.assertFalse(is_valid_cnpj("11222333000182"))


class ClientViewTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user("ju", password="pw"))

    def test_create_stores_digits_and_formats(self):
        response = self.client.post(reverse("clients:create"), {"name": "Ana", "document": VALID_CPF, "email": "a@x.com"})
        ana = Client.objects.get()
        self.assertRedirects(response, ana.get_absolute_url())
        self.assertEqual(ana.document, "52998224725")
        self.assertEqual(ana.document_display, VALID_CPF)

    def test_rejects_invalid_and_duplicate(self):
        response = self.client.post(reverse("clients:create"), {"name": "X", "document": "123.456.789-00"})
        self.assertContains(response, "CPF ou CNPJ inválido")
        Client.objects.create(name="Empresa", document=VALID_CNPJ)
        response = self.client.post(reverse("clients:create"), {"name": "Y", "document": "11222333000181"})
        self.assertContains(response, "Já existe um cliente")

    def test_edit_keeps_own_document(self):
        c = Client.objects.create(name="Ana", document=VALID_CPF)
        self.client.post(reverse("clients:edit", args=[c.pk]), {"name": "Ana Maria", "document": VALID_CPF})
        c.refresh_from_db()
        self.assertEqual(c.name, "Ana Maria")

    def test_search_and_detail_totals(self):
        c = Client.objects.create(name="Ana", document=VALID_CPF)
        sale = Category.objects.create(name="Ensaio", type=EntryType.SALE)
        tx = Transaction.create_with_installments(description="Ensaio", category=sale, total_amount=Decimal("300"),
                                                  transaction_date=date(2026, 1, 1), installments_count=3, client=c)
        tx.installments.get(number=1).mark_paid()
        self.assertContains(self.client.get(reverse("clients:list"), {"q": "529982"}), "Ana")
        response = self.client.get(c.get_absolute_url())
        self.assertEqual(response.context["totals"]["paid"], Decimal("100.00"))
        self.assertEqual(response.context["totals"]["open"], Decimal("200.00"))
        # Delete is refused while the client has sales.
        self.client.post(reverse("clients:delete", args=[c.pk]))
        self.assertTrue(Client.objects.filter(pk=c.pk).exists())
