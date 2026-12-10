from django.urls import path

from apps.employees.views import portal

app_name = "employees"
urlpatterns = [
    path("", portal.directory, name="list"),
    path("nuevo/", portal.edit_profile, name="create"),
    path("<uuid:pk>/", portal.detail, name="detail"),
    path("<uuid:pk>/editar/", portal.edit_profile, name="edit"),
    path("<uuid:pk>/baja/", portal.deactivate, name="deactivate"),
]
