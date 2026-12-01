from django.urls import path

from . import views

app_name = "ads"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("campanhas/<int:pk>/", views.campaign_detail, name="campaign"),
    path("sincronizar/", views.sync_now, name="sync"),
]
