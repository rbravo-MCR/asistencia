from django.core.exceptions import PermissionDenied
from django.db.models import Q, QuerySet

from apps.departments.models import DepartmentSupervisor
from apps.employees.models import Employee

ROLE_HR = "Recursos Humanos"
ROLE_MANAGER = "Jefe de departamento"
ROLE_DIRECTOR = "Director"
ROLE_EMPLOYEE = "Empleado"

PERM_DIRECTOR_APPROVE = "leaves.director_approve_leaverequest"
PERM_HR_MANAGE_LEAVES = "leaves.manage_hr_leaves"


def get_active_employee(user, *, queryset: QuerySet | None = None) -> Employee | None:
    """Devuelve el empleado activo asociado a un usuario activo, o None."""
    if not getattr(user, "is_authenticated", False) or not user.is_active:
        return None
    qs = Employee.objects.all() if queryset is None else queryset
    return qs.filter(user=user, is_active=True, user__is_active=True).first()


def require_active_employee(user, *, queryset: QuerySet | None = None) -> Employee:
    """Devuelve el empleado activo del usuario o lanza PermissionDenied."""
    employee = get_active_employee(user, queryset=queryset)
    if employee is None:
        raise PermissionDenied
    return employee


def get_reviewable_employees(actor: Employee) -> QuerySet:
    """Empleados bajo la jefatura directa o supervisión departamental del actor."""
    scope = Q(manager=actor)
    if actor.user.groups.filter(name=ROLE_MANAGER).exists():
        departments = DepartmentSupervisor.objects.filter(employee=actor).values("department_id")
        # El jefe inmediato tiene prioridad cuando RH asignó uno.
        scope |= Q(department_id__in=departments, manager__isnull=True)
    return Employee.objects.filter(scope).exclude(pk=actor.pk)


def is_hr_user(user) -> bool:
    """Indica si el usuario tiene facultades operativas de Recursos Humanos."""
    if not getattr(user, "is_authenticated", False) or not user.is_active:
        return False
    return (
        user.is_superuser
        or user.has_perm(PERM_HR_MANAGE_LEAVES)
        or user.groups.filter(name=ROLE_HR).exists()
    )


def is_director_user(user) -> bool:
    """Indica si el usuario tiene facultades de visto bueno de Dirección."""
    if not getattr(user, "is_authenticated", False) or not user.is_active:
        return False
    return (
        user.is_superuser
        or user.has_perm(PERM_DIRECTOR_APPROVE)
        or user.groups.filter(name=ROLE_DIRECTOR).exists()
    )


def has_approval_access(user) -> bool:
    """Indica si el usuario puede acceder a la bandeja de aprobaciones."""
    if not getattr(user, "is_authenticated", False) or not user.is_active:
        return False
    if is_hr_user(user) or is_director_user(user):
        return True
    employee = get_active_employee(user)
    return employee is not None and get_reviewable_employees(employee).exists()
