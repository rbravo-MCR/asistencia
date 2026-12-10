import csv
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from apps.reporting.domain import PeriodReport, sanitize_csv_cell
from apps.reporting.forms import ReportFilterForm
from apps.reporting.services import (
    build_attendance_report,
    can_view_reports,
    reportable_departments,
    reportable_employees,
)


def _csv_response(report: PeriodReport) -> HttpResponse:
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    filename = f"reporte-asistencia-{report.start.isoformat()}-{report.end.isoformat()}.csv"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(
        [
            "Departamento",
            "Número",
            "Empleado",
            "Turnos",
            "Entradas",
            "Salidas",
            "Completas",
            "Presencial",
            "Home Office",
            "Guardias",
            "Retardos",
            "Faltas",
            "Salidas sin registro",
            "Justificadas",
            "Justif. pendientes",
            "Días vacaciones",
            "Días permisos",
            "Solicitudes pendientes",
        ]
    )
    for dept in report.departments:
        for row in dept.employees:
            writer.writerow(
                [
                    sanitize_csv_cell(row.department_name),
                    sanitize_csv_cell(row.employee_number),
                    sanitize_csv_cell(row.employee_name),
                    row.scheduled_shifts,
                    row.entries_recorded,
                    row.exits_recorded,
                    row.complete_shifts,
                    row.onsite_entries,
                    row.home_office_entries,
                    row.on_call_shifts,
                    row.lates,
                    row.absences,
                    row.missing_exits,
                    row.justified_incidents,
                    row.pending_justifications,
                    row.approved_vacation_days,
                    row.approved_permit_days,
                    row.pending_leave_requests,
                ]
            )
        t = dept.totals
        writer.writerow(
            [
                sanitize_csv_cell(f"Subtotal {dept.department_name}"),
                "",
                f"{t.employees_count} empleado(s)",
                t.scheduled_shifts,
                t.entries_recorded,
                t.exits_recorded,
                t.complete_shifts,
                t.onsite_entries,
                t.home_office_entries,
                t.on_call_shifts,
                t.lates,
                t.absences,
                t.missing_exits,
                t.justified_incidents,
                t.pending_justifications,
                t.approved_vacation_days,
                t.approved_permit_days,
                t.pending_leave_requests,
            ]
        )
    g = report.grand_totals
    writer.writerow(
        [
            "TOTAL GENERAL",
            "",
            f"{g.employees_count} empleado(s)",
            g.scheduled_shifts,
            g.entries_recorded,
            g.exits_recorded,
            g.complete_shifts,
            g.onsite_entries,
            g.home_office_entries,
            g.on_call_shifts,
            g.lates,
            g.absences,
            g.missing_exits,
            g.justified_incidents,
            g.pending_justifications,
            g.approved_vacation_days,
            g.approved_permit_days,
            g.pending_leave_requests,
        ]
    )
    return response


@never_cache
@login_required
@require_GET
def period_report_view(request):
    if not can_view_reports(request.user):
        raise PermissionDenied

    now = timezone.now()
    today = timezone.localdate(now)
    default_start = today - timedelta(days=6)
    default_end = today
    departments = reportable_departments(request.user)

    has_query = any(key in request.GET for key in ("start", "end", "department"))
    if has_query:
        form = ReportFilterForm(request.GET, departments=departments)
    else:
        form = ReportFilterForm(
            initial={"start": default_start, "end": default_end},
            departments=departments,
        )

    report = None
    selected_department = None
    start, end = default_start, default_end

    if not form.is_bound or form.is_valid():
        if form.is_bound:
            start = form.cleaned_data["start"]
            end = form.cleaned_data["end"]
            selected_department = form.cleaned_data.get("department")

        employees_qs = reportable_employees(request.user)
        if selected_department is not None:
            employees_qs = employees_qs.filter(department=selected_department)

        report = build_attendance_report(employees_qs, start, end, now=now)
        if request.GET.get("format") == "csv":
            return _csv_response(report)

    return render(
        request,
        "reporting/period_report.html",
        {
            "form": form,
            "report": report,
            "start": start,
            "end": end,
            "selected_department": selected_department,
        },
        status=400 if form.errors else 200,
    )
