from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.access_control.policies.approvals import (
    get_active_employee,
    get_reviewable_employees,
    is_hr_user,
)
from apps.employees.models import Employee
from apps.leaves.domain.workflow import LeaveDomainError, LeaveStatus
from apps.leaves.forms import BalanceAdjustmentForm
from apps.leaves.models import BalanceMovement, HrNotification, LeaveRequest, VacationBalance
from apps.leaves.policies import available_approval_scopes
from apps.leaves.services import acknowledge_hr_notification, adjust_vacation_balance

SCOPE_LABELS = {
    "manager": "Jefatura",
    "director": "Dirección",
    "hr": "Recursos Humanos",
}


@never_cache
@login_required
@require_GET
def approvals_inbox(request):
    scopes = available_approval_scopes(request.user)
    if not scopes:
        raise PermissionDenied

    scope = request.GET.get("scope") or scopes[0]
    if scope not in scopes:
        raise PermissionDenied

    show_all = request.GET.get("filter") == "all"
    base_qs = LeaveRequest.objects.select_related("employee", "employee__department")

    notifications_page = None
    unread_count = HrNotification.objects.filter(acknowledged_at__isnull=True).count() if "hr" in scopes else 0

    if scope == "manager":
        if request.user.is_superuser:
            qs = base_qs.exclude(employee__user=request.user)
        else:
            actor_employee = get_active_employee(request.user)
            team = get_reviewable_employees(actor_employee)
            qs = base_qs.filter(employee__in=team)
        if not show_all:
            qs = qs.filter(status=LeaveStatus.PENDING_MANAGER)
    elif scope == "director":
        qs = base_qs.exclude(employee__user=request.user)
        if not show_all:
            qs = qs.filter(status=LeaveStatus.PENDING_DIRECTOR)
    else:
        notif_qs = HrNotification.objects.select_related(
            "leave_request",
            "leave_request__employee",
            "leave_request__employee__department",
            "triggered_by",
            "acknowledged_by",
        )
        if not show_all:
            notif_qs = notif_qs.filter(acknowledged_at__isnull=True)
        notifications_page = Paginator(notif_qs, 20).get_page(request.GET.get("npage"))
        qs = base_qs.filter(status__in=(LeaveStatus.APPROVED, LeaveStatus.CANCELLED))

    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    scope_tabs = [(key, SCOPE_LABELS[key]) for key in scopes]

    return render(
        request,
        "leaves/approvals.html",
        {
            "scope": scope,
            "scope_tabs": scope_tabs,
            "show_all": show_all,
            "page": page,
            "notifications_page": notifications_page,
            "unread_count": unread_count,
            "is_hr": is_hr_user(request.user),
        },
    )


@never_cache
@login_required
@require_POST
def acknowledge_notification(request, pk: int):
    if not is_hr_user(request.user):
        raise PermissionDenied
    get_object_or_404(HrNotification, pk=pk)
    acknowledge_hr_notification(pk, actor_user=request.user)
    messages.success(request, "Notificación marcada como enterada.")
    return redirect(f"{reverse('leaves:approvals')}?scope=hr")


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def vacation_balances(request):
    if not is_hr_user(request.user):
        raise PermissionDenied

    form = BalanceAdjustmentForm()
    status_code = 200
    if request.method == "POST":
        form = BalanceAdjustmentForm(request.POST)
        if form.is_valid():
            try:
                movement = adjust_vacation_balance(
                    form.cleaned_data["employee"],
                    delta_days=form.cleaned_data["delta_days"],
                    actor=request.user,
                    kind=form.cleaned_data["kind"],
                    note=form.cleaned_data["note"],
                )
            except LeaveDomainError as exc:
                form.add_error(None, str(exc))
                status_code = 400
            else:
                messages.success(
                    request,
                    f"Saldo actualizado para {movement.employee.full_name}: "
                    f"{movement.available_after} días disponibles.",
                )
                return redirect("leaves:balances")
        else:
            status_code = 400

    existing_balances = {
        balance.employee_id: balance
        for balance in VacationBalance.objects.select_related("employee")
    }
    employee_rows = [
        {
            "employee": emp,
            "balance": existing_balances.get(emp.pk),
        }
        for emp in Employee.objects.filter(is_active=True).select_related("department")
    ]
    movements = BalanceMovement.objects.select_related(
        "employee", "actor", "leave_request"
    )[:30]

    return render(
        request,
        "leaves/balances.html",
        {
            "form": form,
            "employee_rows": employee_rows,
            "movements": movements,
        },
        status=status_code,
    )
