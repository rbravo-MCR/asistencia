from datetime import date, datetime, time
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.attendance.models import IncidentKind, Justification, Punch, WorkCenter
from apps.departments.models import Department
from apps.employees.models import Employee
from apps.identity.models import User
from apps.leaves.domain import DecisionChoice, LeaveKind, LeaveStatus
from apps.leaves.models import Holiday, LeaveRequest
from apps.leaves.services import (
    DecisionCommand,
    SubmitLeaveCommand,
    adjust_vacation_balance,
    decide_leave_request,
    submit_leave_request,
)
from apps.planning.models import ShiftAssignment, ShiftSlot
from apps.reporting.domain import ReportTotals
from apps.reporting.services import build_attendance_report


class DashboardAndReportsTests(TestCase):
    tz = ZoneInfo("America/Merida")

    @classmethod
    def setUpTestData(cls):
        call_command("seed_roles", verbosity=0)
        cls.dept_res = Department.objects.create(name="Reservas")
        cls.dept_ops = Department.objects.create(name="Operaciones")

        cls.boss = cls._make_employee("jefe", cls.dept_res)
        cls.emp_res = cls._make_employee("ana", cls.dept_res, manager=cls.boss)
        cls.emp_ops = cls._make_employee("luis", cls.dept_ops)
        cls.director = cls._make_employee("dir", cls.dept_ops)
        cls.hr = cls._make_employee("rh", cls.dept_ops)

        cls.director.user.groups.add(Group.objects.get(name="Director"))
        cls.hr.user.groups.add(Group.objects.get(name="Recursos Humanos"))

        cls.center = WorkCenter.objects.create(name="Matriz", latitude=21.0, longitude=-89.6)

        # Turnos en la semana del 7 al 11 de diciembre de 2026.
        cls.day1 = date(2026, 12, 7)
        cls.day2 = date(2026, 12, 8)
        cls.day3 = date(2026, 12, 9)
        cls.slot1 = ShiftSlot.objects.create(
            label="Presencial", date=cls.day1, start=time(8, 0), end=time(17, 0)
        )
        cls.slot2 = ShiftSlot.objects.create(
            label="Presencial", date=cls.day2, start=time(8, 0), end=time(17, 0)
        )
        cls.slot3 = ShiftSlot.objects.create(
            label="Presencial", date=cls.day3, start=time(8, 0), end=time(17, 0)
        )

        # Ana (Reservas): 2 turnos HO (1 guardia), 1 retardo justificado, 1 falta sin entrada.
        ShiftAssignment.objects.create(
            employee=cls.emp_res, date=cls.day1, slot=cls.slot1, modality="HOME_OFFICE", on_call=True
        )
        ShiftAssignment.objects.create(
            employee=cls.emp_res, date=cls.day2, slot=cls.slot2, modality="HOME_OFFICE"
        )
        entry_ana = Punch.objects.create(
            employee=cls.emp_res,
            date=cls.day1,
            slot=cls.slot1,
            modality="HOME_OFFICE",
            on_call=True,
            kind=Punch.Kind.IN,
            occurred_at=datetime(2026, 12, 7, 8, 15, tzinfo=cls.tz),
        )
        Punch.objects.create(
            employee=cls.emp_res,
            date=cls.day1,
            slot=cls.slot1,
            modality="HOME_OFFICE",
            on_call=True,
            kind=Punch.Kind.OUT,
            occurred_at=datetime(2026, 12, 7, 17, 5, tzinfo=cls.tz),
        )
        Justification.objects.create(
            employee=cls.emp_res,
            date=cls.day1,
            kind=IncidentKind.LATE,
            slot=cls.slot1,
            modality="HOME_OFFICE",
            on_call=True,
            entry=entry_ana,
            reason="Problema de red",
            decision=Justification.Decision.APPROVED,
            reviewed_by=cls.boss.user,
            reviewed_at=datetime(2026, 12, 7, 10, 0, tzinfo=cls.tz),
        )
        Justification.objects.create(
            employee=cls.emp_res,
            date=cls.day2,
            kind=IncidentKind.ABSENCE,
            slot=cls.slot2,
            modality="HOME_OFFICE",
            reason="Fuerza mayor",
            decision=Justification.Decision.PENDING,
        )

        # Luis (Operaciones): 1 turno presencial completo a tiempo.
        ShiftAssignment.objects.create(
            employee=cls.emp_ops, date=cls.day1, slot=cls.slot1, modality="ONSITE"
        )
        Punch.objects.create(
            employee=cls.emp_ops,
            date=cls.day1,
            slot=cls.slot1,
            modality="ONSITE",
            kind=Punch.Kind.IN,
            occurred_at=datetime(2026, 12, 7, 7, 58, tzinfo=cls.tz),
            center=cls.center,
            distance_m=1.0,
            accuracy_m=3.0,
        )
        Punch.objects.create(
            employee=cls.emp_ops,
            date=cls.day1,
            slot=cls.slot1,
            modality="ONSITE",
            kind=Punch.Kind.OUT,
            occurred_at=datetime(2026, 12, 7, 17, 2, tzinfo=cls.tz),
            center=cls.center,
            distance_m=1.0,
            accuracy_m=3.0,
        )

        # Vacaciones aprobadas para Ana del 9 al 11 de dic (3 días hábiles, pero el 10 es festivo -> 2 días).
        Holiday.objects.create(date=date(2026, 12, 10), name="Festivo interno")
        adjust_vacation_balance(cls.emp_res, delta_days=10, actor=cls.hr.user, note="Saldo inicial")
        vac = submit_leave_request(
            cls.emp_res,
            SubmitLeaveCommand(
                kind=LeaveKind.VACATION,
                start_date=date(2026, 12, 9),
                end_date=date(2026, 12, 11),
                reason="Descanso",
            ),
            actor_user=cls.emp_res.user,
        )
        decide_leave_request(vac.pk, DecisionCommand(DecisionChoice.APPROVE), actor_user=cls.boss.user)
        decide_leave_request(
            vac.pk, DecisionCommand(DecisionChoice.APPROVE), actor_user=cls.director.user
        )

        # Permiso pendiente para Ana (en etapa de jefatura) y otro en etapa de dirección para Luis.
        submit_leave_request(
            cls.emp_res,
            SubmitLeaveCommand(
                kind=LeaveKind.PERMIT,
                permit_type="MEDICAL",
                start_date=date(2026, 12, 14),
                end_date=date(2026, 12, 14),
                reason="Cita",
            ),
            actor_user=cls.emp_res.user,
        )
        cls.pending_dir_leave = LeaveRequest.objects.create(
            employee=cls.emp_ops,
            kind=LeaveKind.PERMIT,
            permit_type="PERSONAL",
            start_date=date(2026, 12, 11),
            end_date=date(2026, 12, 11),
            days_requested=1,
            reason="Trámite",
            status=LeaveStatus.PENDING_DIRECTOR,
            submitted_by=cls.emp_ops.user,
        )

    @classmethod
    def _make_employee(cls, key, dept, **fields):
        return Employee.objects.create(
            user=User.objects.create_user(f"{key}@example.invalid"),
            department=dept,
            employee_number=f"REP-{key.upper()}",
            first_name=key.capitalize(),
            last_name="Test",
            category="ADMINISTRATIVE",
            hired_at=date(2025, 1, 1),
            **fields,
        )

    def test_period_report_totals_match_employee_detail_in_postgresql(self):
        now = datetime(2026, 12, 11, 19, 0, tzinfo=self.tz)
        report = build_attendance_report(
            Employee.objects.filter(is_active=True),
            date(2026, 12, 7),
            date(2026, 12, 11),
            now=now,
        )

        # Verificación matemática exacta: cada departamento cuadra con sus empleados y total general cuadra con ambos.
        for dept in report.departments:
            self.assertEqual(dept.totals, ReportTotals.from_rows(dept.employees))
        self.assertEqual(
            report.grand_totals,
            ReportTotals.from_totals(d.totals for d in report.departments),
        )
        self.assertEqual(report.grand_totals, ReportTotals.from_rows(report.employees))

        by_number = {row.employee_number: row for row in report.employees}
        ana = by_number["REP-ANA"]
        self.assertEqual(ana.scheduled_shifts, 2)
        self.assertEqual(ana.entries_recorded, 1)
        self.assertEqual(ana.complete_shifts, 1)
        self.assertEqual(ana.home_office_entries, 1)
        self.assertEqual(ana.on_call_shifts, 1)
        self.assertEqual(ana.lates, 1)
        self.assertEqual(ana.absences, 1)
        self.assertEqual(ana.justified_incidents, 1)
        self.assertEqual(ana.pending_justifications, 1)
        self.assertEqual(ana.approved_vacation_days, 2)

        luis = by_number["REP-LUIS"]
        self.assertEqual(luis.scheduled_shifts, 1)
        self.assertEqual(luis.complete_shifts, 1)
        self.assertEqual(luis.onsite_entries, 1)
        self.assertEqual(luis.total_incidents, 0)
        self.assertEqual(luis.pending_leave_requests, 1)

        self.assertEqual(report.grand_totals.scheduled_shifts, 3)
        self.assertEqual(report.grand_totals.entries_recorded, 2)
        self.assertEqual(report.grand_totals.complete_shifts, 2)
        self.assertEqual(report.grand_totals.total_incidents, 2)
        self.assertEqual(report.grand_totals.approved_vacation_days, 2)
        self.assertEqual(report.grand_totals.pending_leave_requests, 1)

    def test_report_view_permissions_department_filter_and_csv(self):
        url = reverse("reporting:period_report")

        # Empleado sin equipo no accede a reportes.
        self.client.force_login(self.emp_res.user)
        self.assertEqual(self.client.get(url).status_code, 403)

        # Jefe ve solo su alcance (Reservas) y no puede ver Operaciones.
        self.client.force_login(self.boss.user)
        with patch("django.utils.timezone.now", return_value=datetime(2026, 12, 11, 19, 0, tzinfo=self.tz)):
            resp = self.client.get(url, {"start": "2026-12-07", "end": "2026-12-11"})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Ana Test")
        self.assertNotContains(resp, "Luis Test")

        # RH ve ambos departamentos, puede filtrar y exportar CSV.
        self.client.force_login(self.hr.user)
        with patch("django.utils.timezone.now", return_value=datetime(2026, 12, 11, 19, 0, tzinfo=self.tz)):
            filtered = self.client.get(
                url,
                {
                    "start": "2026-12-07",
                    "end": "2026-12-11",
                    "department": str(self.dept_res.pk),
                },
            )
            self.assertEqual(filtered.status_code, 200)
            self.assertContains(filtered, "Ana Test")
            self.assertNotContains(filtered, "Luis Test")

            csv_resp = self.client.get(
                url,
                {"start": "2026-12-07", "end": "2026-12-11", "format": "csv"},
            )
        self.assertEqual(csv_resp.status_code, 200)
        self.assertEqual(csv_resp["Content-Type"], "text/csv; charset=utf-8")
        body = csv_resp.content.decode("utf-8-sig")
        self.assertIn("TOTAL GENERAL", body)
        self.assertIn("Subtotal Reservas", body)
        self.assertIn("Ana Test", body)
        self.assertIn("Luis Test", body)

    def test_dashboard_adapts_to_employee_manager_director_and_hr_roles(self):
        dash_url = reverse("dashboard")
        fixed_now = datetime(2026, 12, 10, 10, 0, tzinfo=self.tz)

        # Empleado: ve su saldo (8 disponibles tras aprobar 2) y su solicitud pendiente.
        self.client.force_login(self.emp_res.user)
        with patch("django.utils.timezone.now", return_value=fixed_now):
            emp_resp = self.client.get(dash_url)
        self.assertEqual(emp_resp.status_code, 200)
        self.assertContains(emp_resp, "Días de vacaciones disponibles")
        self.assertContains(emp_resp, "Mis solicitudes en curso")

        # Jefe: ve justificación pendiente y solicitud pendiente de Ana.
        self.client.force_login(self.boss.user)
        with patch("django.utils.timezone.now", return_value=fixed_now):
            boss_resp = self.client.get(dash_url)
        self.assertEqual(boss_resp.status_code, 200)
        self.assertContains(boss_resp, "Justificaciones pendientes de revisión")
        self.assertContains(boss_resp, "Por autorizar (Jefatura)")
        self.assertContains(boss_resp, "Ana Test")

        # Director: ve solicitud de Luis esperando visto bueno.
        self.client.force_login(self.director.user)
        with patch("django.utils.timezone.now", return_value=fixed_now):
            dir_resp = self.client.get(dash_url)
        self.assertEqual(dir_resp.status_code, 200)
        self.assertContains(dir_resp, "Visto bueno (Dirección)")
        self.assertContains(dir_resp, f"#{self.pending_dir_leave.pk}")

        # RH: ve notificación pendiente de las vacaciones aprobadas de Ana.
        self.client.force_login(self.hr.user)
        with patch("django.utils.timezone.now", return_value=fixed_now):
            hr_resp = self.client.get(dash_url)
        self.assertEqual(hr_resp.status_code, 200)
        self.assertContains(hr_resp, "Notificaciones pendientes para RH")
        self.assertContains(hr_resp, "Ana Test")
