from datetime import timedelta

from django.utils import timezone

from apps.access_control.policies.approvals import (
    get_active_employee,
    get_reviewable_employees,
    is_director_user,
    is_hr_user,
)
from apps.attendance.models import Justification, Punch
from apps.attendance.services.incidents import detect_incidents
from apps.attendance.services.punch import current_shifts
from apps.leaves.domain.workflow import PENDING_LEAVE_STATUSES, LeaveStatus
from apps.leaves.models import HrNotification, LeaveRequest
from apps.leaves.services.balances import get_or_create_balance
from apps.planning.models import ShiftAssignment
from apps.reporting.services.reports import can_view_reports, reportable_employees


def _role_badges(user, *, has_team: bool) -> list[str]:
    badges: list[str] = []
    if user.is_superuser:
        badges.append("Administrador")
    if is_hr_user(user) and not user.is_superuser:
        badges.append("Recursos Humanos")
    if is_director_user(user) and not user.is_superuser:
        badges.append("Dirección")
    if has_team:
        badges.append("Jefatura")
    if not badges:
        badges.append("Empleado")
    return badges


def _own_today_status(employee, now) -> dict:
    today = timezone.localdate(now)
    shifts = current_shifts(employee, now)
    today_shift = shifts.get(today)
    punches_today = list(
        Punch.objects.filter(employee=employee, date=today).order_by("occurred_at")
    )
    entry = next((p for p in punches_today if p.kind == Punch.Kind.IN), None)
    exit_punch = next((p for p in punches_today if p.kind == Punch.Kind.OUT), None)

    if not employee.requires_attendance:
        label = "Exento de marcaje"
    elif entry and exit_punch:
        label = "Jornada completa"
    elif entry:
        label = f"Entrada {timezone.localtime(entry.occurred_at):%H:%M}"
    elif today_shift:
        label = "Pendiente de entrada"
    else:
        label = "Sin turno asignado hoy"

    return {
        "label": label,
        "shift": today_shift,
        "entry": entry,
        "exit": exit_punch,
    }


def build_dashboard_summary(user, *, now=None) -> dict:
    """Construye el resumen del dashboard adaptado al rol del usuario autenticado."""
    now = timezone.now() if now is None else now
    today = timezone.localdate(now)
    week_start = today - timedelta(days=6)

    own_employee = get_active_employee(user)
    team_qs = get_reviewable_employees(own_employee) if own_employee else None
    has_team = bool(team_qs is not None and team_qs.exists())
    is_hr = is_hr_user(user)
    is_director = is_director_user(user)
    can_reports = can_view_reports(user)

    # Resumen personal del empleado (si tiene ficha activa).
    own_attendance = _own_today_status(own_employee, now) if own_employee else None
    own_balance = get_or_create_balance(own_employee) if own_employee else None
    own_pending_leaves = (
        LeaveRequest.objects.filter(employee=own_employee, status__in=PENDING_LEAVE_STATUSES)[:5]
        if own_employee
        else []
    )
    own_pending_leaves_count = (
        LeaveRequest.objects.filter(
            employee=own_employee, status__in=PENDING_LEAVE_STATUSES
        ).count()
        if own_employee
        else 0
    )

    own_recent_incidents = []
    if own_employee:
        detected = {
            (inc.date, inc.kind): inc
            for inc in detect_incidents([own_employee], week_start, today, now)
        }
        saved = {
            (case.date, case.kind): case
            for case in Justification.objects.filter(
                employee=own_employee, date__range=(week_start, today)
            )
        }
        merged = {**detected, **saved}
        own_recent_incidents = sorted(
            merged.values(), key=lambda item: (-item.date.toordinal(), item.kind)
        )[:6]

    # Alcance de supervisión / dirección / RH.
    scope_employees = reportable_employees(user) if can_reports else None
    team_attendance = None
    if scope_employees is not None:
        scope_ids = list(scope_employees.values_list("pk", flat=True))
        scheduled_today = ShiftAssignment.objects.filter(
            employee_id__in=scope_ids,
            date=today,
            slot__isnull=False,
        ).count()
        entered_today = (
            Punch.objects.filter(
                employee_id__in=scope_ids,
                date=today,
                kind=Punch.Kind.IN,
            )
            .values("employee_id")
            .distinct()
            .count()
        )
        team_attendance = {
            "active_employees": len(scope_ids),
            "scheduled_today": scheduled_today,
            "entered_today": entered_today,
        }

    pending_justifications = []
    pending_justifications_count = 0
    if user.is_superuser:
        just_qs = Justification.objects.filter(
            decision=Justification.Decision.PENDING
        ).select_related("employee").order_by("-date", "-submitted_at")
        pending_justifications_count = just_qs.count()
        pending_justifications = list(just_qs[:6])
    elif has_team:
        just_qs = Justification.objects.filter(
            employee__in=team_qs, decision=Justification.Decision.PENDING
        ).select_related("employee").order_by("-date", "-submitted_at")
        pending_justifications_count = just_qs.count()
        pending_justifications = list(just_qs[:6])

    pending_manager_leaves = []
    pending_manager_count = 0
    if user.is_superuser:
        mgr_qs = (
            LeaveRequest.objects.filter(status=LeaveStatus.PENDING_MANAGER)
            .exclude(employee__user=user)
            .select_related("employee", "employee__department")
        )
        pending_manager_count = mgr_qs.count()
        pending_manager_leaves = list(mgr_qs[:6])
    elif has_team:
        mgr_qs = LeaveRequest.objects.filter(
            employee__in=team_qs, status=LeaveStatus.PENDING_MANAGER
        ).select_related("employee", "employee__department")
        pending_manager_count = mgr_qs.count()
        pending_manager_leaves = list(mgr_qs[:6])

    pending_director_leaves = []
    pending_director_count = 0
    if is_director:
        dir_qs = (
            LeaveRequest.objects.filter(status=LeaveStatus.PENDING_DIRECTOR)
            .exclude(employee__user=user)
            .select_related("employee", "employee__department")
        )
        pending_director_count = dir_qs.count()
        pending_director_leaves = list(dir_qs[:6])

    unread_hr_notifications = []
    unread_hr_count = 0
    if is_hr:
        notif_qs = HrNotification.objects.filter(acknowledged_at__isnull=True).select_related(
            "leave_request", "leave_request__employee"
        )
        unread_hr_count = notif_qs.count()
        unread_hr_notifications = list(notif_qs[:6])

    total_actionable_approvals = pending_manager_count + pending_director_count + unread_hr_count

    return {
        "today": today,
        "week_start": week_start,
        "display_name": own_employee.full_name if own_employee else user.email,
        "role_badges": _role_badges(user, has_team=has_team),
        "own_employee": own_employee,
        "own_attendance": own_attendance,
        "own_balance": own_balance,
        "own_recent_incidents": own_recent_incidents,
        "own_pending_leaves": own_pending_leaves,
        "own_pending_leaves_count": own_pending_leaves_count,
        "has_team": has_team,
        "is_hr": is_hr,
        "is_director": is_director,
        "can_reports": can_reports,
        "team_attendance": team_attendance,
        "pending_justifications": pending_justifications,
        "pending_justifications_count": pending_justifications_count,
        "pending_manager_leaves": pending_manager_leaves,
        "pending_manager_count": pending_manager_count,
        "pending_director_leaves": pending_director_leaves,
        "pending_director_count": pending_director_count,
        "unread_hr_notifications": unread_hr_notifications,
        "unread_hr_count": unread_hr_count,
        "total_actionable_approvals": total_actionable_approvals,
    }
