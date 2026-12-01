from django.urls import path

from . import views

app_name = "agenda"

urlpatterns = [
    path("", views.month_view, name="month"),
    path("novo/", views.appointment_form, name="create"),
    path("<int:pk>/", views.appointment_form, name="edit"),
    path("<int:pk>/sincronizar/", views.appointment_sync, name="sync"),
    path("<int:pk>/apagar/", views.appointment_delete, name="delete"),
]
