from datetime import date, datetime, time
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.attendance.models import Punch, WorkCenter
from apps.attendance_credentials.services.assign_pin import assign_pin
from apps.core.services import audit_hr_readiness
from apps.departments.models import Department
from apps.employees.models import Employee
from apps.identity.models import User
from apps.leaves.domain import LeaveStatus, NotificationEvent
from apps.leaves.models import HrNotification, LeaveRequest, VacationBalance
from apps.planning.models import ShiftAssignment, ShiftChange, ShiftSlot
from apps.reporting.domain import ReportTotals
from apps.reporting.services import build_attendance_report


class PilotEndToEndPostgreSQLTests(TestCase):
    """Piloto integral: presencial, Home Office y guardias desde asignación hasta reporte."""

    tz = ZoneInfo("America/Merida")

    def _create_worker(self, key: str, dept: Department, *, manager=None, category="OPERATIONAL"):
        user = User.objects.create_user(f"piloto-{key}@example.invalid", "PilotoPass-2026!")
        emp = Employee.objects.create(
            user=user,
            department=dept,
            employee_number=f"PLT-{key.upper()}",
            first_name=key.capitalize(),
            last_name="Piloto",
            category=category,
            hired_at=date(2025, 1, 15),
            manager=manager,
        )
        pin = assign_pin(emp)
        return emp, pin

    def test_complete_pilot_onsite_home_office_on_call_from_shift_to_report(self):
        # 1. Roles base y festivos oficiales de México 2026.
        call_command("seed_roles", verbosity=0)
        call_command("seed_mx_holidays", year=[2026], verbosity=0)

        admin = User.objects.create_superuser("piloto-admin@example.invalid", "AdminPass-2026!")
        dept_admin = Department.objects.create(name="Administración")
        dept_res = Department.objects.create(name="Reservas")
        dept_ac = Department.objects.create(name="Atención a Clientes")

        director, _ = self._create_worker("dir", dept_admin, category="ADMINISTRATIVE")
        director.user.groups.add(Group.objects.get(name="Director"))
        hr, _ = self._create_worker("rh", dept_admin, manager=director, category="ADMINISTRATIVE")
        hr.user.groups.add(Group.objects.get(name="Recursos Humanos"))
        boss, _ = self._create_worker("jefe", dept_res, manager=director)
        boss.user.groups.add(Group.objects.get(name="Jefe de departamento"))

        # Director tiene a sí mismo cubierto solo si RH/admin supervisa o asignamos supervisor para auditoría limpia:
        Employee.objects.filter(pk=director.pk).update(manager=hr)

        emp_onsite, pin_onsite = self._create_worker(
            "presencial", dept_admin, manager=boss, category="ADMINISTRATIVE"
        )
        emp_ho, pin_ho = self._create_worker("homeoffice", dept_res, manager=boss)
        emp_guardia, pin_guardia = self._create_worker("guardia", dept_ac, manager=boss)

        # 2. Configurar centro de trabajo real y autorizar empleados presenciales desde Configuración.
        self.client.force_login(admin)
        self.assertEqual(
            self.client.post(
                reverse("core:configuration"),
                {
                    "section": "centers",
                    "name": "Oficina Mérida Centro",
                    "latitude": 20.9674,
                    "longitude": -89.5926,
                    "radius_m": 25,
                    "max_accuracy_m": 15,
                },
            ).status_code,
            302,
        )
        center = WorkCenter.objects.get(name="Oficina Mérida Centro")
        self.assertEqual(
            self.client.post(
                reverse("core:center_employees", args=[center.pk]),
                {"employees": [str(emp_onsite.pk), str(director.pk), str(hr.pk)]},
            ).status_code,
            302,
        )

        # 3. Cargar saldos iniciales de vacaciones respaldados por RH.
        for emp in (director, hr, boss, emp_onsite, emp_ho, emp_guardia):
            call_command(
                "vacation_balance",
                employee=emp.employee_number,
                days=12,
                actor=hr.user.email,
                note="Saldo inicial piloto RH 2026",
                verbosity=0,
            )

        # Auditoría de preparación con RH: cero bloqueantes y cero avisos.
        readiness = audit_hr_readiness(reference_year=2026)
        self.assertFalse(readiness.has_blocking_issues, readiness.findings)
        self.assertEqual(readiness.findings, ())

        # 4. Asignación de turnos: Presencial, Home Office y Guardia nocturna.
        day = date(2026, 12, 7)
        slot_onsite = ShiftSlot.objects.create(
            label="Presencial", date=day, start=time(8, 0), end=time(17, 0)
        )
        slot_ho = ShiftSlot.objects.create(
            label="Reservas HO", date=day, start=time(9, 0), end=time(18, 0)
        )
        slot_night = ShiftSlot.objects.create(
            label="Guardia Nocturna", date=day, start=time(22, 0), end=time(6, 0)
        )

        self.assertEqual(
            self.client.post(
                reverse("planning:assign_slot", args=[slot_onsite.pk]),
                {"employee": str(emp_onsite.pk)},
            ).status_code,
            302,
        )
        self.assertEqual(
            self.client.post(
                reverse("planning:save_day", args=[emp_ho.pk, day.isoformat()]),
                {"slot": str(slot_ho.pk), "modality": "HOME_OFFICE"},
            ).status_code,
            302,
        )
        self.assertEqual(
            self.client.post(
                reverse("planning:save_day", args=[emp_guardia.pk, day.isoformat()]),
                {"slot": str(slot_night.pk), "modality": "HOME_OFFICE", "on_call": "on"},
            ).status_code,
            302,
        )
        self.assertEqual(ShiftAssignment.objects.filter(date=day).count(), 3)
        self.assertGreaterEqual(ShiftChange.objects.filter(date=day).count(), 3)

        # 5. Marcajes reales de los 3 escenarios.
        portal_url = reverse("attendance:portal")

        # 5a. Presencial: entrada y salida con GPS dentro del radio autorizado.
        self.client.force_login(emp_onsite.user)
        with patch("django.utils.timezone.now", return_value=datetime(2026, 12, 7, 7, 57, tzinfo=self.tz)):
            self.assertEqual(
                self.client.post(
                    portal_url,
                    {
                        "date": day.isoformat(),
                        "kind": Punch.Kind.IN,
                        "pin": pin_onsite,
                        "center": str(center.pk),
                        "latitude": "20.9674",
                        "longitude": "-89.5926",
                        "accuracy": "5",
                    },
                ).status_code,
                302,
            )
        with patch("django.utils.timezone.now", return_value=datetime(2026, 12, 7, 17, 2, tzinfo=self.tz)):
            self.assertEqual(
                self.client.post(
                    portal_url,
                    {
                        "date": day.isoformat(),
                        "kind": Punch.Kind.OUT,
                        "pin": pin_onsite,
                        "center": str(center.pk),
                        "latitude": "20.9674",
                        "longitude": "-89.5926",
                        "accuracy": "5",
                    },
                ).status_code,
                302,
            )

        # 5b. Home Office: entrada con retardo (09:12), salida a tiempo, justificación aprobada por jefe.
        self.client.force_login(emp_ho.user)
        with patch("django.utils.timezone.now", return_value=datetime(2026, 12, 7, 9, 12, tzinfo=self.tz)):
            self.assertEqual(
                self.client.post(
                    portal_url,
                    {"date": day.isoformat(), "kind": Punch.Kind.IN, "pin": pin_ho},
                ).status_code,
                302,
            )
        with patch("django.utils.timezone.now", return_value=datetime(2026, 12, 7, 18, 0, tzinfo=self.tz)):
            self.assertEqual(
                self.client.post(
                    portal_url,
                    {"date": day.isoformat(), "kind": Punch.Kind.OUT, "pin": pin_ho},
                ).status_code,
                302,
            )
        inc_url = reverse("attendance:incident", args=[emp_ho.pk, day.isoformat(), "LATE"])
        with patch("django.utils.timezone.now", return_value=datetime(2026, 12, 7, 18, 5, tzinfo=self.tz)):
            self.assertEqual(
                self.client.post(inc_url, {"reason": "Reinicio de router"}).status_code,
                302,
            )
        self.client.force_login(boss.user)
        with patch("django.utils.timezone.now", return_value=datetime(2026, 12, 7, 18, 10, tzinfo=self.tz)):
            self.assertEqual(
                self.client.post(inc_url, {"decision": "APPROVED", "note": "Validado"}).status_code,
                302,
            )

        # 5c. Guardia nocturna: entrada 22:00 del 7 dic y salida 06:05 del 8 dic.
        self.client.force_login(emp_guardia.user)
        with patch("django.utils.timezone.now", return_value=datetime(2026, 12, 7, 22, 0, tzinfo=self.tz)):
            self.assertEqual(
                self.client.post(
                    portal_url,
                    {"date": day.isoformat(), "kind": Punch.Kind.IN, "pin": pin_guardia},
                ).status_code,
                302,
            )
        with patch("django.utils.timezone.now", return_value=datetime(2026, 12, 8, 6, 5, tzinfo=self.tz)):
            self.assertEqual(
                self.client.post(
                    portal_url,
                    {"date": day.isoformat(), "kind": Punch.Kind.OUT, "pin": pin_guardia},
                ).status_code,
                302,
            )

        # 6. Vacaciones aprobadas + permiso aprobado en la misma semana del piloto.
        self.client.force_login(emp_onsite.user)
        self.assertEqual(
            self.client.post(
                reverse("leaves:vacations"),
                {"start_date": "2026-12-09", "end_date": "2026-12-10", "reason": "Piloto vac"},
            ).status_code,
            302,
        )
        vac = LeaveRequest.objects.get(employee=emp_onsite)
        self.client.force_login(boss.user)
        self.client.post(reverse("leaves:detail", args=[vac.pk]), {"action": "decide", "decision": "APPROVE"})
        self.client.force_login(director.user)
        self.client.post(reverse("leaves:detail", args=[vac.pk]), {"action": "decide", "decision": "APPROVE"})
        vac.refresh_from_db()
        self.assertEqual(vac.status, LeaveStatus.APPROVED)
        self.assertEqual(VacationBalance.objects.get(employee=emp_onsite).available_days, 10)
        self.assertTrue(
            HrNotification.objects.filter(leave_request=vac, event=NotificationEvent.APPROVED).exists()
        )

        # 7. Reporte consolidado del piloto: los totales cuadran exactamente con el detalle.
        report_now = datetime(2026, 12, 11, 20, 0, tzinfo=self.tz)
        report = build_attendance_report(
            Employee.objects.filter(is_active=True),
            date(2026, 12, 7),
            date(2026, 12, 11),
            now=report_now,
        )
        for dept in report.departments:
            self.assertEqual(dept.totals, ReportTotals.from_rows(dept.employees))
        self.assertEqual(
            report.grand_totals,
            ReportTotals.from_totals(d.totals for d in report.departments),
        )
        self.assertEqual(report.grand_totals.scheduled_shifts, 3)
        self.assertEqual(report.grand_totals.complete_shifts, 3)
        self.assertEqual(report.grand_totals.onsite_entries, 1)
        self.assertEqual(report.grand_totals.home_office_entries, 2)
        self.assertEqual(report.grand_totals.on_call_shifts, 1)
        self.assertEqual(report.grand_totals.lates, 1)
        self.assertEqual(report.grand_totals.justified_incidents, 1)
        self.assertEqual(report.grand_totals.approved_vacation_days, 2)
