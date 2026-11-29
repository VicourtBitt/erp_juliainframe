from django.db import models

from .constants import (
    BILLING_SHORT_LABELS, DELETED_STATUS, FINAL_STATUSES, PAID_STATUSES, STATUS_LABELS, BillingType,
)


class AsaasCharge(models.Model):
    """An Asaas payment (cobrança) issued for one local installment."""

    installment = models.ForeignKey(
        "finance.Installment", on_delete=models.PROTECT, related_name="asaas_charges"
    )
    asaas_id = models.CharField("ID no Asaas", max_length=40, unique=True)
    billing_type = models.CharField("forma de pagamento", max_length=20, choices=BillingType.choices)
    status = models.CharField(max_length=40, default="PENDING")
    value = models.DecimalField("valor", max_digits=12, decimal_places=2)
    due_date = models.DateField("vencimento")
    invoice_url = models.URLField("link da fatura", max_length=500, blank=True)
    bank_slip_url = models.URLField("link do boleto", max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    last_synced_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "cobrança Asaas"
        verbose_name_plural = "cobranças Asaas"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.asaas_id} ({self.status})"

    @property
    def is_active(self):
        return self.status != DELETED_STATUS

    @property
    def is_open(self):
        return self.status not in FINAL_STATUSES

    @property
    def is_paid(self):
        return self.status in PAID_STATUSES

    @property
    def billing_short_label(self):
        return BILLING_SHORT_LABELS.get(self.billing_type, self.billing_type)

    @property
    def status_label(self):
        return STATUS_LABELS.get(self.status, self.status)


class WebhookEvent(models.Model):
    """Every webhook call received, for idempotency and auditing."""

    event_id = models.CharField(max_length=80, unique=True)
    event = models.CharField(max_length=60)
    payment_id = models.CharField(max_length=40, blank=True, db_index=True)
    payload = models.JSONField()
    received_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    error = models.TextField(blank=True)

    class Meta:
        verbose_name = "evento de webhook"
        verbose_name_plural = "eventos de webhook"
        ordering = ["-received_at"]

    def __str__(self):
        return f"{self.event} {self.payment_id}"
