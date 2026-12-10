from django.db.models import Q, QuerySet

from apps.departments.models import DepartmentSupervisor
from apps.employees.models import Employee


def get_accessible_employees(user) -> QuerySet:
    """Obtiene los empleados visibles para un usuario autorizado."""

    queryset = Employee.objects.all()

    if not user.is_authenticated or not user.is_active:
        return queryset.none()

    if user.is_superuser:
        return queryset

    if user.groups.filter(name="Recursos Humanos").exists() and user.has_perm(
        "employees.view_employee"
    ):
        return queryset

    own_employee = Employee.objects.filter(user=user).first()

    if own_employee is None:
        return queryset.none()

    supervised_departments = DepartmentSupervisor.objects.filter(
        employee=own_employee,
    ).values("department_id")

    is_manager = user.groups.filter(name="Jefe de departamento").exists()

    if is_manager:
        return queryset.filter(
            Q(department_id__in=supervised_departments) | Q(pk=own_employee.pk)
        ).distinct()

    return queryset.filter(pk=own_employee.pk)
