import unittest
from datetime import date
from uuid import uuid4

from apps.leaves.domain import LeaveKind
from apps.reporting.domain import (
    EmployeeReportRow,
    ReportTotals,
    build_period_report,
    count_overlap_leave_days,
    sanitize_csv_cell,
)


class ReportingDomainTests(unittest.TestCase):
    def test_totals_reconcile_with_departments_and_employees(self):
        dept_a, dept_b = uuid4(), uuid4()
        rows = [
            EmployeeReportRow(
                employee_id=uuid4(),
                employee_number="E1",
                employee_name="Ana",
                department_id=dept_a,
                department_name="Operaciones",
                scheduled_shifts=5,
                entries_recorded=5,
                exits_recorded=4,
                complete_shifts=4,
                onsite_entries=5,
                lates=1,
                missing_exits=1,
                justified_incidents=1,
                approved_vacation_days=2,
            ),
            EmployeeReportRow(
                employee_id=uuid4(),
                employee_number="E2",
                employee_name="Beto",
                department_id=dept_a,
                department_name="Operaciones",
                scheduled_shifts=4,
                entries_recorded=3,
                exits_recorded=3,
                complete_shifts=3,
                home_office_entries=3,
                on_call_shifts=1,
                absences=1,
                pending_justifications=1,
                approved_permit_days=1,
                pending_leave_requests=1,
            ),
            EmployeeReportRow(
                employee_id=uuid4(),
                employee_number="E3",
                employee_name="Carla",
                department_id=dept_b,
                department_name="Reservas",
                scheduled_shifts=3,
                entries_recorded=3,
                exits_recorded=3,
                complete_shifts=3,
                home_office_entries=3,
                approved_vacation_days=3,
            ),
        ]

        report = build_period_report(date(2026, 12, 7), date(2026, 12, 13), rows)

        self.assertEqual([d.department_name for d in report.departments], ["Operaciones", "Reservas"])
        for dept in report.departments:
            self.assertEqual(dept.totals, ReportTotals.from_rows(dept.employees))
        self.assertEqual(
            report.grand_totals,
            ReportTotals.from_totals(d.totals for d in report.departments),
        )
        self.assertEqual(report.grand_totals, ReportTotals.from_rows(report.employees))
        self.assertEqual(report.grand_totals.scheduled_shifts, 12)
        self.assertEqual(report.grand_totals.total_incidents, 3)
        self.assertEqual(report.grand_totals.approved_vacation_days, 5)
        self.assertEqual(report.grand_totals.approved_permit_days, 1)

    def test_count_overlap_leave_days_clips_to_report_window(self):
        # Vacaciones lunes 14 a viernes 18; reporte solo miércoles 16 a domingo 20 -> 3 días.
        days = count_overlap_leave_days(
            LeaveKind.VACATION,
            date(2026, 12, 14),
            date(2026, 12, 18),
            date(2026, 12, 16),
            date(2026, 12, 20),
        )
        self.assertEqual(days, 3)

        # Vacaciones viernes 18 a lunes 21; reporte solo sábado 19 y domingo 20 -> 0 días hábiles.
        weekend_only = count_overlap_leave_days(
            LeaveKind.VACATION,
            date(2026, 12, 18),
            date(2026, 12, 21),
            date(2026, 12, 19),
            date(2026, 12, 20),
        )
        self.assertEqual(weekend_only, 0)

    def test_sanitize_csv_cell_prevents_formula_injection(self):
        self.assertEqual(sanitize_csv_cell("=SUM(A1:A2)"), "'=SUM(A1:A2)")
        self.assertEqual(sanitize_csv_cell("+123"), "'+123")
        self.assertEqual(sanitize_csv_cell("-1"), "'-1")
        self.assertEqual(sanitize_csv_cell("@cmd"), "'@cmd")
        self.assertEqual(sanitize_csv_cell("Reservas"), "Reservas")
