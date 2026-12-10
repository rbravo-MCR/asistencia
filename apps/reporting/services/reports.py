from collections import defaultdict
from datetime import date

from django.db.models import Q, QuerySet
from django.utils import timezone

from apps.access_control.policies.approvals import (
    get_active_employee,
    get_reviewable_employees,
    has_approval_access,
    is_director_user,
    is_hr_user,
)
from apps.attendance.models import IncidentKind, Justification, Punch
from apps.attendance.services.incidents import detect_incidents
from apps.departments.models import Department
from apps.employees.models import Employee
from apps.leaves.domain.workflow import (
    ACTIVE_LEAVE_STATUSES,
    PENDING_LEAVE_STATUSES,
    LeaveKind,
    LeaveStatus,
)
from apps.leaves.models import Holiday, LeaveRequest
from apps.planning.domain.modality import WorkModality
from apps.planning.models import ShiftAssignment
from apps.reporting.domain import (
    EmployeeReportRow,
    PeriodReport,
    build_period_report,
    count_overlap_leave_days,
)


def can_view_reports(user) -> bool:
    """Jefes con equipo, Dirección, RH y superusuarios pueden consultar reportes."""
    return has_approval_access(user)


def reportable_employees(user) -> QuerySet:
    """Empleados activos visibles en reportes para el usuario autenticado."""
    base = Employee.objects.filter(is_active=True).select_related("department")
    if not getattr(user, "is_authenticated", False) or not user.is_active:
        return base.none()
    if user.is_superuser or is_hr_user(user) or is_director_user(user):
        return base
    actor_employee = get_active_employee(user)
    if actor_employee is None:
        return base.none()
    team = get_reviewable_employees(actor_employee)
    if not team.exists():
        return base.none()
    return base.filter(Q(pk__in=team.values("pk")) | Q(pk=actor_employee.pk)).distinct()


def reportable_departments(user) -> QuerySet:
    """Departamentos disponibles para filtrar en el reporte del usuario."""
    employees = reportable_employees(user)
    return Department.objects.filter(
        pk__in=employees.values("department_id")
    ).order_by("name")


def build_attendance_report(
    employees_qs: QuerySet,
    start: date,
    end: date,
    *,
    now=None,
) -> PeriodReport:
    """Construye el reporte consolidado por periodo y departamento con totales cuadrados."""
    now = timezone.now() if now is None else now
    employees = list(employees_qs.select_related("department"))
    if not employees:
        return build_period_report(start, end, ())

    employee_ids = [emp.pk for emp in employees]

    scheduled_count: dict = defaultdict(int)
    on_call_count: dict = defaultdict(int)
    scheduled_dates_by_emp: dict = defaultdict(set)
    for assignment in ShiftAssignment.objects.filter(
        employee_id__in=employee_ids,
        slot__isnull=False,
        date__range=(start, end),
    ).only("employee_id", "date", "on_call"):
        scheduled_count[assignment.employee_id] += 1
        scheduled_dates_by_emp[assignment.employee_id].add(assignment.date)
        if assignment.on_call:
            on_call_count[assignment.employee_id] += 1

    entries_by_emp: dict = defaultdict(set)
    exits_by_emp: dict = defaultdict(set)
    onsite_entries: dict = defaultdict(int)
    home_office_entries: dict = defaultdict(int)
    for punch in Punch.objects.filter(
        employee_id__in=employee_ids,
        date__range=(start, end),
        occurred_at__lte=now,
    ).only("employee_id", "date", "kind", "modality"):
        if punch.kind == Punch.Kind.IN:
            entries_by_emp[punch.employee_id].add(punch.date)
            if punch.modality == WorkModality.ONSITE:
                onsite_entries[punch.employee_id] += 1
            else:
                home_office_entries[punch.employee_id] += 1
        else:
            exits_by_emp[punch.employee_id].add(punch.date)

    # Incidencias detectadas + justificaciones guardadas (deduplicadas por empleado/fecha/tipo).
    incident_keys: dict[tuple, str] = {}
    for incident in detect_incidents(employees, start, end, now):
        incident_keys[(incident.employee.pk, incident.date, incident.kind)] = incident.kind

    justified_count: dict = defaultdict(int)
    pending_justifications_count: dict = defaultdict(int)
    for case in Justification.objects.filter(
        employee_id__in=employee_ids,
        date__range=(start, end),
    ).only("employee_id", "date", "kind", "decision"):
        incident_keys[(case.employee_id, case.date, case.kind)] = case.kind
        if case.decision == Justification.Decision.APPROVED:
            justified_count[case.employee_id] += 1
        elif case.decision == Justification.Decision.PENDING:
            pending_justifications_count[case.employee_id] += 1

    lates: dict = defaultdict(int)
    absences: dict = defaultdict(int)
    missing_exits: dict = defaultdict(int)
    for (emp_id, _day, _key_kind), kind in incident_keys.items():
        if kind == IncidentKind.LATE:
            lates[emp_id] += 1
        elif kind == IncidentKind.ABSENCE:
            absences[emp_id] += 1
        elif kind == IncidentKind.MISSING_EXIT:
            missing_exits[emp_id] += 1

    holidays = frozenset(
        Holiday.objects.filter(is_active=True, date__range=(start, end)).values_list(
            "date", flat=True
        )
    )
    approved_vac_days: dict = defaultdict(int)
    approved_permit_days: dict = defaultdict(int)
    pending_leaves: dict = defaultdict(int)
    for leave_req in LeaveRequest.objects.filter(
        employee_id__in=employee_ids,
        status__in=ACTIVE_LEAVE_STATUSES,
        start_date__lte=end,
        end_date__gte=start,
    ).only("employee_id", "kind", "status", "start_date", "end_date"):
        if leave_req.status == LeaveStatus.APPROVED:
            days = count_overlap_leave_days(
                leave_req.kind,
                leave_req.start_date,
                leave_req.end_date,
                start,
                end,
                holidays=holidays,
                scheduled_dates=scheduled_dates_by_emp.get(leave_req.employee_id, ()),
            )
            if leave_req.kind == LeaveKind.VACATION:
                approved_vac_days[leave_req.employee_id] += days
            else:
                approved_permit_days[leave_req.employee_id] += days
        elif leave_req.status in PENDING_LEAVE_STATUSES:
            pending_leaves[leave_req.employee_id] += 1

    rows = [
        EmployeeReportRow(
            employee_id=emp.pk,
            employee_number=emp.employee_number,
            employee_name=emp.full_name,
            department_id=emp.department_id,
            department_name=emp.department.name,
            scheduled_shifts=scheduled_count[emp.pk],
            entries_recorded=len(entries_by_emp[emp.pk]),
            exits_recorded=len(exits_by_emp[emp.pk]),
            complete_shifts=len(entries_by_emp[emp.pk] & exits_by_emp[emp.pk]),
            onsite_entries=onsite_entries[emp.pk],
            home_office_entries=home_office_entries[emp.pk],
            on_call_shifts=on_call_count[emp.pk],
            lates=lates[emp.pk],
            absences=absences[emp.pk],
            missing_exits=missing_exits[emp.pk],
            justified_incidents=justified_count[emp.pk],
            pending_justifications=pending_justifications_count[emp.pk],
            approved_vacation_days=approved_vac_days[emp.pk],
            approved_permit_days=approved_permit_days[emp.pk],
            pending_leave_requests=pending_leaves[emp.pk],
        )
        for emp in employees
    ]
    return build_period_report(start, end, rows)
