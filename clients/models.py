import re

from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse


def only_digits(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def _check_digit(numbers: list[int], weights: list[int]) -> int:
    rest = sum(n * w for n, w in zip(numbers, weights)) % 11
    return 0 if rest < 2 else 11 - rest


def is_valid_cpf(digits: str) -> bool:
    if len(digits) != 11 or digits == digits[0] * 11:
        return False
    nums = [int(d) for d in digits]
    d1 = _check_digit(nums[:9], list(range(10, 1, -1)))
    d2 = _check_digit(nums[:9] + [d1], list(range(11, 1, -1)))
    return nums[9:] == [d1, d2]


def is_valid_cnpj(digits: str) -> bool:
    if len(digits) != 14 or digits == digits[0] * 14:
        return False
    nums = [int(d) for d in digits]
    w1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    d1 = _check_digit(nums[:12], w1)
    d2 = _check_digit(nums[:12] + [d1], [6] + w1)
    return nums[12:] == [d1, d2]


def validate_cpf_cnpj(value: str):
    digits = only_digits(value)
    if (len(digits) == 11 and is_valid_cpf(digits)) or (len(digits) == 14 and is_valid_cnpj(digits)):
        return
    raise ValidationError("CPF ou CNPJ inválido.")


def format_document(digits: str) -> str:
    if len(digits) == 11:
        return f"{digits[:3]}.{digits[3:6]}.{digits[6:9]}-{digits[9:]}"
    if len(digits) == 14:
        return f"{digits[:2]}.{digits[2:5]}.{digits[5:8]}/{digits[8:12]}-{digits[12:]}"
    return digits


class Client(models.Model):
    """A customer. Required by Asaas (name + CPF/CNPJ) before charging."""

    name = models.CharField("nome / razão social", max_length=200)
    document = models.CharField(
        "CPF/CNPJ", max_length=14, unique=True, validators=[validate_cpf_cnpj],
        help_text="Pode digitar com ou sem pontuação.",
    )
    email = models.EmailField("e-mail", blank=True, help_text="Usado pelo Asaas para enviar as cobranças.")
    phone = models.CharField("celular", max_length=20, blank=True)
    postal_code = models.CharField("CEP", max_length=9, blank=True)
    address = models.CharField("endereço", max_length=200, blank=True)
    address_number = models.CharField("número", max_length=20, blank=True)
    complement = models.CharField("complemento", max_length=100, blank=True)
    city = models.CharField("cidade / UF", max_length=100, blank=True)
    notes = models.TextField("observações", blank=True)
    asaas_customer_id = models.CharField("ID no Asaas", max_length=40, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "cliente"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("clients:detail", args=[self.pk])

    def save(self, *args, **kwargs):
        self.document = only_digits(self.document)
        super().save(*args, **kwargs)

    @property
    def document_display(self):
        return format_document(self.document)
