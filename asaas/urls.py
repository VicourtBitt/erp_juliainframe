from django.urls import path

from . import views

app_name = "asaas"

urlpatterns = [
    path("", views.overview, name="overview"),
    path("webhook/", views.webhook, name="webhook"),
    path("sincronizar/", views.sync, name="sync"),
    path("vendas/<int:transaction_pk>/cobrar/", views.charge_create, name="charge_create"),
    path("cobrancas/<int:pk>/", views.charge_payment_info, name="charge_info"),
    path("cobrancas/<int:pk>/cancelar/", views.charge_cancel, name="charge_cancel"),
    path("cobrancas/<int:pk>/atualizar/", views.charge_refresh, name="charge_refresh"),
]
