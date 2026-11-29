from django.urls import path

from . import views

app_name = "clients"

urlpatterns = [
    path("", views.client_list, name="list"),
    path("novo/", views.client_form, name="create"),
    path("<int:pk>/", views.client_detail, name="detail"),
    path("<int:pk>/editar/", views.client_form, name="edit"),
    path("<int:pk>/apagar/", views.client_delete, name="delete"),
]
