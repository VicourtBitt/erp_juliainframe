"""Asaas enumerations used by the integration."""

from django.db import models


class BillingType(models.TextChoices):
    UNDEFINED = "UNDEFINED", "Cliente escolhe (Pix, boleto ou cartão)"
    PIX = "PIX", "Pix"
    BOLETO = "BOLETO", "Boleto"
    CREDIT_CARD = "CREDIT_CARD", "Cartão de crédito"


# Compact labels for tables.
BILLING_SHORT_LABELS = {
    "UNDEFINED": "Pix/boleto/cartão",
    "PIX": "Pix",
    "BOLETO": "Boleto",
    "CREDIT_CARD": "Cartão",
}

# Payment statuses that mean the money was received.
PAID_STATUSES = {"RECEIVED", "CONFIRMED", "RECEIVED_IN_CASH"}
# Statuses after which nothing else is expected (sync skips them).
FINAL_STATUSES = PAID_STATUSES | {"REFUNDED", "DELETED"}
DELETED_STATUS = "DELETED"

STATUS_LABELS = {
    "PENDING": "Aguardando pagamento",
    "OVERDUE": "Vencida",
    "RECEIVED": "Recebida",
    "CONFIRMED": "Confirmada",
    "RECEIVED_IN_CASH": "Recebida em dinheiro",
    "REFUNDED": "Estornada",
    "REFUND_REQUESTED": "Estorno solicitado",
    "REFUND_IN_PROGRESS": "Estorno em andamento",
    "CHARGEBACK_REQUESTED": "Chargeback solicitado",
    "CHARGEBACK_DISPUTE": "Em disputa de chargeback",
    "AWAITING_CHARGEBACK_REVERSAL": "Aguardando reversão de chargeback",
    "DUNNING_REQUESTED": "Em negativação",
    "DUNNING_RECEIVED": "Recuperada",
    "AWAITING_RISK_ANALYSIS": "Em análise de risco",
    "DELETED": "Cancelada",
}

# Webhook events that carry a payment object we act on.
EVENT_PAYMENT_DELETED = "PAYMENT_DELETED"
