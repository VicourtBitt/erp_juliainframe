from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("login/", auth_views.LoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("", include("core.urls")),
    path("financeiro/", include("finance.urls")),
    path("recibos/", include("receipts.urls")),
    path("contratos/", include("contracts.urls")),
    path("mercado/", include("market.urls")),
    path("clientes/", include("clients.urls")),
    path("asaas/", include("asaas.urls")),
    path("telegram/", include("telegram_bot.urls")),
    path("agenda/", include("agenda.urls")),
    path("anuncios/", include("ads.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
