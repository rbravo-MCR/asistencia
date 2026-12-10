from django.urls import path

from apps.departments.views_portal import (
    DepartmentCreateView,
    DepartmentDetailView,
    DepartmentListView,
    DepartmentUpdateView,
    SupervisorAssignView,
    SupervisorRemoveView,
)

app_name = "departments"

urlpatterns = [
    path("", DepartmentListView.as_view(), name="list"),
    path("nuevo/", DepartmentCreateView.as_view(), name="create"),
    path("<str:pk>/", DepartmentDetailView.as_view(), name="detail"),
    path("<str:pk>/editar/", DepartmentUpdateView.as_view(), name="edit"),
    path("<str:pk>/supervisores/asignar/", SupervisorAssignView.as_view(), name="assign_supervisor"),
    path("<str:pk>/supervisores/<str:assignment_pk>/retirar/", SupervisorRemoveView.as_view(), name="remove_supervisor"),
]
