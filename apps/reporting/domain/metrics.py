from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from apps.leaves.domain.days import count_requested_days
from apps.leaves.domain.workflow import InvalidDateRangeError, LeaveKind


@dataclass(frozen=True)
class EmployeeReportRow:
    employee_id: UUID
    employee_number: str
    employee_name: str
    department_id: UUID
    department_name: str
    scheduled_shifts: int = 0
    entries_recorded: int = 0
    exits_recorded: int = 0
    complete_shifts: int = 0
    onsite_entries: int = 0
    home_office_entries: int = 0
    on_call_shifts: int = 0
    lates: int = 0
    absences: int = 0
    missing_exits: int = 0
    justified_incidents: int = 0
    pending_justifications: int = 0
    approved_vacation_days: int = 0
    approved_permit_days: int = 0
    pending_leave_requests: int = 0

    @property
    def total_incidents(self) -> int:
        return self.lates + self.absences + self.missing_exits


@dataclass(frozen=True)
class ReportTotals:
    employees_count: int = 0
    scheduled_shifts: int = 0
    entries_recorded: int = 0
    exits_recorded: int = 0
    complete_shifts: int = 0
    onsite_entries: int = 0
    home_office_entries: int = 0
    on_call_shifts: int = 0
    lates: int = 0
    absences: int = 0
    missing_exits: int = 0
    justified_incidents: int = 0
    pending_justifications: int = 0
    approved_vacation_days: int = 0
    approved_permit_days: int = 0
    pending_leave_requests: int = 0

    @property
    def total_incidents(self) -> int:
        return self.lates + self.absences + self.missing_exits

    @classmethod
    def from_rows(cls, rows: Iterable[EmployeeReportRow]) -> ReportTotals:
        row_list = list(rows)
        return cls(
            employees_count=len(row_list),
            scheduled_shifts=sum(r.scheduled_shifts for r in row_list),
            entries_recorded=sum(r.entries_recorded for r in row_list),
            exits_recorded=sum(r.exits_recorded for r in row_list),
            complete_shifts=sum(r.complete_shifts for r in row_list),
            onsite_entries=sum(r.onsite_entries for r in row_list),
            home_office_entries=sum(r.home_office_entries for r in row_list),
            on_call_shifts=sum(r.on_call_shifts for r in row_list),
            lates=sum(r.lates for r in row_list),
            absences=sum(r.absences for r in row_list),
            missing_exits=sum(r.missing_exits for r in row_list),
            justified_incidents=sum(r.justified_incidents for r in row_list),
            pending_justifications=sum(r.pending_justifications for r in row_list),
            approved_vacation_days=sum(r.approved_vacation_days for r in row_list),
            approved_permit_days=sum(r.approved_permit_days for r in row_list),
            pending_leave_requests=sum(r.pending_leave_requests for r in row_list),
        )

    @classmethod
    def from_totals(cls, items: Iterable[ReportTotals]) -> ReportTotals:
        totals_list = list(items)
        return cls(
            employees_count=sum(t.employees_count for t in totals_list),
            scheduled_shifts=sum(t.scheduled_shifts for t in totals_list),
            entries_recorded=sum(t.entries_recorded for t in totals_list),
            exits_recorded=sum(t.exits_recorded for t in totals_list),
            complete_shifts=sum(t.complete_shifts for t in totals_list),
            onsite_entries=sum(t.onsite_entries for t in totals_list),
            home_office_entries=sum(t.home_office_entries for t in totals_list),
            on_call_shifts=sum(t.on_call_shifts for t in totals_list),
            lates=sum(t.lates for t in totals_list),
            absences=sum(t.absences for t in totals_list),
            missing_exits=sum(t.missing_exits for t in totals_list),
            justified_incidents=sum(t.justified_incidents for t in totals_list),
            pending_justifications=sum(t.pending_justifications for t in totals_list),
            approved_vacation_days=sum(t.approved_vacation_days for t in totals_list),
            approved_permit_days=sum(t.approved_permit_days for t in totals_list),
            pending_leave_requests=sum(t.pending_leave_requests for t in totals_list),
        )


@dataclass(frozen=True)
class DepartmentReportSummary:
    department_id: UUID
    department_name: str
    employees: tuple[EmployeeReportRow, ...]
    totals: ReportTotals


@dataclass(frozen=True)
class PeriodReport:
    start: date
    end: date
    departments: tuple[DepartmentReportSummary, ...]
    employees: tuple[EmployeeReportRow, ...]
    grand_totals: ReportTotals


def build_period_report(
    start: date,
    end: date,
    rows: Iterable[EmployeeReportRow],
) -> PeriodReport:
    """Agrupa filas por departamento y calcula subtotales y total general desde la misma fuente."""
    grouped: dict[tuple[UUID, str], list[EmployeeReportRow]] = defaultdict(list)
    for row in rows:
        grouped[(row.department_id, row.department_name)].append(row)

    departments: list[DepartmentReportSummary] = []
    ordered_rows: list[EmployeeReportRow] = []

    for (dept_id, dept_name), dept_rows in sorted(
        grouped.items(), key=lambda item: (item[0][1].casefold(), str(item[0][0]))
    ):
        sorted_dept_rows = tuple(
            sorted(dept_rows, key=lambda r: (r.employee_name.casefold(), r.employee_number))
        )
        ordered_rows.extend(sorted_dept_rows)
        departments.append(
            DepartmentReportSummary(
                department_id=dept_id,
                department_name=dept_name,
                employees=sorted_dept_rows,
                totals=ReportTotals.from_rows(sorted_dept_rows),
            )
        )

    all_rows = tuple(ordered_rows)
    return PeriodReport(
        start=start,
        end=end,
        departments=tuple(departments),
        employees=all_rows,
        grand_totals=ReportTotals.from_rows(all_rows),
    )


def count_overlap_leave_days(
    kind: str | LeaveKind,
    req_start: date,
    req_end: date,
    period_start: date,
    period_end: date,
    *,
    holidays: Collection[date] = (),
    scheduled_dates: Collection[date] = (),
) -> int:
    """Calcula cuántos días de una solicitud aprobada caen dentro del periodo reportado."""
    clipped_start = max(req_start, period_start)
    clipped_end = min(req_end, period_end)
    if clipped_end < clipped_start:
        return 0
    try:
        return count_requested_days(
            kind,
            clipped_start,
            clipped_end,
            holidays=holidays,
            scheduled_dates=scheduled_dates,
        )
    except InvalidDateRangeError:
        return 0


def sanitize_csv_cell(value) -> str:
    """Neutraliza fórmulas en celdas de texto al exportar CSV."""
    text = str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text}"
    return text
