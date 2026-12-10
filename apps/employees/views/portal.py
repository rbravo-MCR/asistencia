from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, connection, transaction
from django.db.models import Q, Value
from django.db.models.functions import Concat
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_http_methods

from apps.access_control.policies.employee_access import get_accessible_employees
from apps.attendance_credentials.models import AttendanceCredential
from apps.employees.forms.portal import EmployeeForm
from apps.employees.services.commands import OnboardEmployeeCommand
from apps.employees.services.onboard_employee import onboard_employee
from apps.identity.passwords import PROVISIONAL_PASSWORD


def is_hr(user):
    return user.is_superuser or user.groups.filter(name="Recursos Humanos").exists()


def visible_employees(user):
    return get_accessible_employees(user).select_related(
        "department", "position", "manager", "user"
    )


def can_edit(user, employee):
    if not (is_hr(user) and user.has_perm("employees.change_employee")):
        return False
    return user.is_superuser or not (employee.user.is_superuser or employee.user.is_staff)


@login_required
@permission_required("employees.view_employee", raise_exception=True)
@require_GET
def directory(request):
    employees = visible_employees(request.user)
    query = request.GET.get("q", "").strip()[:250]
    status = request.GET.get("estado", "")
    if query:
        employees = employees.annotate(name=Concat("first_name", Value(" "), "last_name")).filter(
            Q(name__icontains=query)
            | Q(employee_number__icontains=query)
            | Q(department__name__icontains=query)
            | Q(position__name__icontains=query)
        )
    if status in ("activo", "baja"):
        employees = employees.filter(is_active=status == "activo")
    page = Paginator(employees, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "employees/list.html",
        {
            "page": page,
            "query": query,
            "status": status,
            "can_add": is_hr(request.user) and request.user.has_perm("employees.add_employee"),
        },
    )


@login_required
@permission_required("employees.view_employee", raise_exception=True)
@never_cache
@require_GET
def detail(request, pk):
    employee = get_object_or_404(visible_employees(request.user), pk=pk)
    edit = can_edit(request.user, employee)
    return render(
        request,
        "employees/detail.html",
        {
            "employee": employee,
            "can_edit": edit,
            "can_deactivate": edit and employee.is_active and employee.user_id != request.user.pk,
            "private": is_hr(request.user) or employee.user_id == request.user.pk,
            "initial_pin": request.session.pop(f"employee_pin_{pk}", None),
        },
    )


def lock_directory():
    # Serialize hierarchy changes so two simultaneous manager edits cannot create a cycle.
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(582016, 1)")


@login_required
@permission_required("employees.view_employee", raise_exception=True)
@never_cache
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
@transaction.atomic
def edit_profile(request, pk=None):
    perm = "employees.change_employee" if pk else "employees.add_employee"
    if not (is_hr(request.user) and request.user.has_perm(perm)):
        raise PermissionDenied
    employees = visible_employees(request.user)
    if request.method == "POST":
        lock_directory()
        employees = employees.select_for_update(of=("self", "user"))
    employee = get_object_or_404(employees, pk=pk) if pk else None
    if employee and not can_edit(request.user, employee):
        raise PermissionDenied
    form = EmployeeForm(request.POST if request.method == "POST" else None, instance=employee)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            with transaction.atomic():
                if pk:
                    employee.user.email = data["email"]
                    employee.user.save(update_fields=["email", "updated_at"])
                    form.save()
                else:
                    profile = form.instance
                    result = onboard_employee(
                        OnboardEmployeeCommand(
                            email=data["email"],
                            password=None,
                            employee_number=f"MCR-{profile.pk.hex[:16].upper()}",
                            first_name=profile.first_name,
                            last_name=profile.last_name,
                            department_id=profile.department_id,
                            category=profile.category,
                            hired_at=profile.hired_at,
                            birth_date=profile.birth_date,
                            manager_id=profile.manager_id,
                            position_id=profile.position_id,
                            rfc=profile.rfc,
                            nss=profile.nss,
                            address=profile.address,
                            mobile=profile.mobile,
                            bank=profile.bank,
                            clabe=profile.clabe,
                        )
                    )
        except IntegrityError as exc:
            constraint = getattr(getattr(exc.__cause__, "diag", None), "constraint_name", "")
            field = {
                "identity_user_email_ci_unique": "email",
                "identity_users_email_key": "email",
                "employee_rfc_unique": "rfc",
                "employee_nss_unique": "nss",
            }.get(constraint)
            if not field:
                raise
            form.add_error(field, "Este dato ya está registrado.")
        else:
            if not pk:
                pk = result.employee_id
                request.session[f"employee_pin_{pk}"] = result.pin
            messages.success(request, "Empleado guardado.")
            return redirect("employees:detail", pk=pk)
    return render(
        request,
        "employees/form.html",
        {"form": form, "employee": employee, "provisional_password": PROVISIONAL_PASSWORD},
    )


@login_required
@permission_required(("employees.view_employee", "employees.change_employee"), raise_exception=True)
@require_http_methods(["GET", "POST"])
@transaction.atomic
def deactivate(request, pk):
    employees = visible_employees(request.user)
    if request.method == "POST":
        lock_directory()
        employees = employees.select_for_update(of=("self", "user"))
    employee = get_object_or_404(employees, pk=pk)
    if not can_edit(request.user, employee) or employee.user_id == request.user.pk:
        raise PermissionDenied
    if request.method == "POST":
        employee.is_active = False
        employee.save(update_fields=["is_active", "updated_at"])
        employee.user.is_active = False
        employee.user.save(update_fields=["is_active", "updated_at"])
        AttendanceCredential.objects.filter(employee=employee).update(is_active=False)
        messages.success(request, "Empleado dado de baja.")
        return redirect("employees:detail", pk=pk)
    return render(request, "employees/deactivate.html", {"employee": employee})
