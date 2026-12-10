from django.urls import path

from .views import assign_user_roles, role_edit, roles_list, sync_roles

app_name = "access_control"

urlpatterns = [
    path("", roles_list, name="roles"),
    path("sincronizar/", sync_roles, name="sync_roles"),
    path("usuarios/", assign_user_roles, name="assign_user_roles"),
    path("<int:pk>/", role_edit, name="role_edit"),
]
