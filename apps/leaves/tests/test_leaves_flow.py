from datetime import date, datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.departments.models import Department, DepartmentSupervisor
from apps.employees.models import Employee
from apps.identity.models import User
from apps.leaves.domain import (
    ApprovalStage,
    DecisionChoice,
    LeaveKind,
    LeaveStatus,
    NotificationEvent,
)
from apps.leaves.models import (
    ApprovalEvent,
    BalanceMovement,
    Holiday,
    HrNotification,
    LeaveRequest,
    VacationBalance,
)
from apps.leaves.services import DecisionCommand, decide_leave_request


class FakeNotifier:
    """Dobles de prueba para validar inversión de dependencias (DIP)."""

    def __init__(self):
        self.calls = []

    def notify(self, leave_request, event, actor_user, note=""):
        self.calls.append((leave_request.pk, event, actor_user.pk, note))
        return None


class LeavesPostgreSQLFlowTests(TestCase):
    tz = ZoneInfo("America/Merida")

    @classmethod
    def setUpTestData(cls):
        call_command("seed_roles", verbosity=0)
        cls.dept = Department.objects.create(name="Operaciones")
        cls.boss = cls._make_employee("jefe", cls.dept)
        cls.employee = cls._make_employee("ana", cls.dept, manager=cls.boss)
        cls.director = cls._make_employee("director", cls.dept)
        cls.hr = cls._make_employee("rh", cls.dept)
        cls.outsider = cls._make_employee("externo", cls.dept)

        cls.director.user.groups.add(Group.objects.get(name="Director"))
        cls.hr.user.groups.add(Group.objects.get(name="Recursos Humanos"))

    @classmethod
    def _make_employee(cls, key, dept, **fields):
        return Employee.objects.create(
            user=User.objects.create_user(f"{key}@example.invalid"),
            department=dept,
            employee_number=f"EMP-{key.upper()}",
            first_name=key.capitalize(),
            last_name="Prueba",
            category="ADMINISTRATIVE",
            hired_at=date(2025, 1, 10),
            **fields,
        )

    def _grant_days(self, employee, days, note="Saldo anual 2026"):
        self.client.force_login(self.hr.user)
        response = self.client.post(
            reverse("leaves:balances"),
            {
                "employee": str(employee.pk),
                "kind": BalanceMovement.Kind.GRANT,
                "delta_days": days,
                "note": note,
            },
        )
        self.assertEqual(response.status_code, 302)

    def test_full_vacation_flow_with_cancellation_and_balance_refund_in_postgres(self):
        # 1. RH asigna 12 días de vacaciones al empleado.
        self._grant_days(self.employee, 12)
        balance = VacationBalance.objects.get(employee=self.employee)
        self.assertEqual((balance.available_days, balance.reserved_days, balance.used_days), (12, 0, 0))

        # 2. Empleado solicita vacaciones del lunes 14 al miércoles 16 de diciembre (3 días hábiles).
        self.client.force_login(self.employee.user)
        with patch("django.utils.timezone.now", return_value=datetime(2026, 12, 10, 9, 0, tzinfo=self.tz)):
            resp = self.client.post(
                reverse("leaves:vacations"),
                {
                    "start_date": "2026-12-14",
                    "end_date": "2026-12-16",
                    "reason": "Viaje familiar",
                },
            )
        self.assertEqual(resp.status_code, 302)
        leave_request = LeaveRequest.objects.get(employee=self.employee)
        self.assertEqual(leave_request.kind, LeaveKind.VACATION)
        self.assertEqual(leave_request.days_requested, 3)
        self.assertEqual(leave_request.status, LeaveStatus.PENDING_MANAGER)

        balance.refresh_from_db()
        self.assertEqual((balance.available_days, balance.reserved_days, balance.used_days), (9, 3, 0))

        detail_url = reverse("leaves:detail", args=[leave_request.pk])

        # Un externo no puede ver ni modificar la solicitud.
        self.client.force_login(self.outsider.user)
        self.assertEqual(self.client.get(detail_url).status_code, 404)

        # El empleado no puede auto-autorizarse.
        self.client.force_login(self.employee.user)
        self.assertEqual(
            self.client.post(detail_url, {"action": "decide", "decision": "APPROVE"}).status_code,
            403,
        )

        # Dirección no puede saltarse la autorización del jefe.
        self.client.force_login(self.director.user)
        self.assertEqual(
            self.client.post(detail_url, {"action": "decide", "decision": "APPROVE"}).status_code,
            403,
        )

        # 3. Jefe directo autoriza la solicitud -> pasa a Dirección.
        self.client.force_login(self.boss.user)
        inbox = self.client.get(reverse("leaves:approvals"))
        self.assertContains(inbox, f"#{leave_request.pk}")
        resp = self.client.post(
            detail_url,
            {"action": "decide", "decision": "APPROVE", "note": "Cobertura confirmada"},
        )
        self.assertEqual(resp.status_code, 302)
        leave_request.refresh_from_db()
        self.assertEqual(leave_request.status, LeaveStatus.PENDING_DIRECTOR)
        balance.refresh_from_db()
        self.assertEqual((balance.available_days, balance.reserved_days, balance.used_days), (9, 3, 0))
        self.assertEqual(HrNotification.objects.count(), 0)

        # 4. Director da visto bueno -> Aprobada, consume saldo y notifica a RH.
        self.client.force_login(self.director.user)
        dir_inbox = self.client.get(reverse("leaves:approvals"), {"scope": "director"})
        self.assertContains(dir_inbox, f"#{leave_request.pk}")
        resp = self.client.post(
            detail_url,
            {"action": "decide", "decision": "APPROVE", "note": "Visto bueno"},
        )
        self.assertEqual(resp.status_code, 302)
        leave_request.refresh_from_db()
        self.assertEqual(leave_request.status, LeaveStatus.APPROVED)
        balance.refresh_from_db()
        self.assertEqual((balance.available_days, balance.reserved_days, balance.used_days), (9, 0, 3))

        approved_notif = HrNotification.objects.get(
            leave_request=leave_request, event=NotificationEvent.APPROVED
        )
        self.assertFalse(approved_notif.is_acknowledged)

        # 5. RH ve la notificación y marca enterado.
        self.client.force_login(self.hr.user)
        hr_inbox = self.client.get(reverse("leaves:approvals"), {"scope": "hr"})
        self.assertContains(hr_inbox, approved_notif.message)
        ack_resp = self.client.post(
            reverse("leaves:acknowledge_notification", args=[approved_notif.pk])
        )
        self.assertEqual(ack_resp.status_code, 302)
        approved_notif.refresh_from_db()
        self.assertTrue(approved_notif.is_acknowledged)
        self.assertEqual(approved_notif.acknowledged_by, self.hr.user)

        # 6. Empleado cancela antes de la fecha de inicio -> devuelve los 3 días y avisa a RH.
        self.client.force_login(self.employee.user)
        with patch("django.utils.timezone.localdate", return_value=date(2026, 12, 11)):
            cancel_resp = self.client.post(
                detail_url,
                {"action": "cancel", "reason": "Cambio de planes"},
            )
        self.assertEqual(cancel_resp.status_code, 302)
        leave_request.refresh_from_db()
        self.assertEqual(leave_request.status, LeaveStatus.CANCELLED)

        balance.refresh_from_db()
        self.assertEqual((balance.available_days, balance.reserved_days, balance.used_days), (12, 0, 0))

        # No se puede cancelar dos veces.
        with patch("django.utils.timezone.localdate", return_value=date(2026, 12, 11)):
            dup_cancel = self.client.post(
                detail_url,
                {"action": "cancel", "reason": "Segundo intento"},
            )
        self.assertEqual(dup_cancel.status_code, 409)

        # Verifica historial completo de decisiones y movimientos de saldo.
        actions = list(
            ApprovalEvent.objects.filter(leave_request=leave_request).values_list("action", flat=True)
        )
        self.assertEqual(
            actions,
            ["SUBMITTED", "MANAGER_APPROVED", "DIRECTOR_APPROVED", "CANCELLED"],
        )
        movement_kinds = list(
            BalanceMovement.objects.filter(employee=self.employee)
            .order_by("pk")
            .values_list("kind", "available_after", "reserved_after", "used_after")
        )
        self.assertEqual(
            movement_kinds,
            [
                ("GRANT", 12, 0, 0),
                ("RESERVE", 9, 3, 0),
                ("CONSUME", 9, 0, 3),
                ("REFUND", 12, 0, 0),
            ],
        )
        self.assertTrue(
            HrNotification.objects.filter(
                leave_request=leave_request, event=NotificationEvent.CANCELLED
            ).exists()
        )

    def test_rejection_releases_reserved_days_and_requires_comment(self):
        self._grant_days(self.employee, 5)
        self.client.force_login(self.employee.user)
        self.client.post(
            reverse("leaves:vacations"),
            {"start_date": "2026-12-14", "end_date": "2026-12-15", "reason": "Descanso"},
        )
        leave_request = LeaveRequest.objects.get(employee=self.employee)
        detail_url = reverse("leaves:detail", args=[leave_request.pk])

        self.client.force_login(self.boss.user)
        self.assertEqual(
            self.client.post(detail_url, {"action": "decide", "decision": "REJECT"}).status_code,
            400,
        )
        resp = self.client.post(
            detail_url,
            {"action": "decide", "decision": "REJECT", "note": "Cierre de mes"},
        )
        self.assertEqual(resp.status_code, 302)

        leave_request.refresh_from_db()
        self.assertEqual(leave_request.status, LeaveStatus.REJECTED)
        balance = VacationBalance.objects.get(employee=self.employee)
        self.assertEqual((balance.available_days, balance.reserved_days, balance.used_days), (5, 0, 0))
        self.assertEqual(HrNotification.objects.count(), 0)

    def test_permit_uses_department_supervisor_fallback_and_does_not_touch_balance(self):
        # Empleado sin jefe directo -> supervisado por Jefe de departamento asignado.
        Employee.objects.filter(pk=self.employee.pk).update(manager=None)
        supervisor = self.outsider
        supervisor.user.groups.add(Group.objects.get(name="Jefe de departamento"))
        DepartmentSupervisor.objects.create(
            employee=supervisor, department=self.dept, assigned_by=self.hr.user
        )

        self.client.force_login(self.employee.user)
        resp = self.client.post(
            reverse("leaves:permits"),
            {
                "permit_type": "MEDICAL",
                "start_date": "2026-12-19",
                "end_date": "2026-12-19",
                "reason": "Consulta médica",
            },
        )
        self.assertEqual(resp.status_code, 302)
        permit = LeaveRequest.objects.get(employee=self.employee)
        self.assertEqual(permit.kind, LeaveKind.PERMIT)
        self.assertEqual(permit.days_requested, 1)
        self.assertEqual(BalanceMovement.objects.count(), 0)

        detail_url = reverse("leaves:detail", args=[permit.pk])
        self.client.force_login(supervisor.user)
        self.assertEqual(
            self.client.post(detail_url, {"action": "decide", "decision": "APPROVE"}).status_code,
            302,
        )
        self.client.force_login(self.director.user)
        self.assertEqual(
            self.client.post(detail_url, {"action": "decide", "decision": "APPROVE"}).status_code,
            302,
        )
        permit.refresh_from_db()
        self.assertEqual(permit.status, LeaveStatus.APPROVED)
        self.assertEqual(BalanceMovement.objects.count(), 0)
        self.assertTrue(
            HrNotification.objects.filter(
                leave_request=permit, event=NotificationEvent.APPROVED
            ).exists()
        )

    def test_started_approved_leave_can_only_be_cancelled_by_hr(self):
        self._grant_days(self.employee, 4)
        self.client.force_login(self.employee.user)
        self.client.post(
            reverse("leaves:vacations"),
            {"start_date": "2026-12-14", "end_date": "2026-12-15", "reason": "Vacaciones"},
        )
        req = LeaveRequest.objects.get(employee=self.employee)
        detail_url = reverse("leaves:detail", args=[req.pk])

        self.client.force_login(self.boss.user)
        self.client.post(detail_url, {"action": "decide", "decision": "APPROVE"})
        self.client.force_login(self.director.user)
        self.client.post(detail_url, {"action": "decide", "decision": "APPROVE"})

        # En la fecha de inicio, el empleado ya no puede cancelar por sí mismo.
        self.client.force_login(self.employee.user)
        with patch("django.utils.timezone.localdate", return_value=date(2026, 12, 14)):
            resp = self.client.post(detail_url, {"action": "cancel", "reason": "Me presenté"})
        self.assertEqual(resp.status_code, 403)

        # RH sí puede cancelar y reembolsar el saldo.
        self.client.force_login(self.hr.user)
        with patch("django.utils.timezone.localdate", return_value=date(2026, 12, 14)):
            resp = self.client.post(detail_url, {"action": "cancel", "reason": "Regresó a laborar"})
        self.assertEqual(resp.status_code, 302)
        balance = VacationBalance.objects.get(employee=self.employee)
        self.assertEqual((balance.available_days, balance.reserved_days, balance.used_days), (4, 0, 0))
        cancel_event = ApprovalEvent.objects.get(leave_request=req, action="CANCELLED")
        self.assertEqual(cancel_event.stage, ApprovalStage.HR)

    def test_insufficient_balance_and_overlap_and_holiday_rules(self):
        Holiday.objects.create(date=date(2026, 12, 15), name="Festivo de prueba")
        self._grant_days(self.employee, 2)

        self.client.force_login(self.employee.user)
        # 14 a 17 sin festivo serían 4, con festivo el 15 son 3 -> supera saldo de 2.
        too_many = self.client.post(
            reverse("leaves:vacations"),
            {"start_date": "2026-12-14", "end_date": "2026-12-17", "reason": "Excede saldo"},
        )
        self.assertEqual(too_many.status_code, 400)
        self.assertEqual(LeaveRequest.objects.count(), 0)

        # 14 a 16 con festivo el 15 = exactamente 2 días -> permitido.
        ok = self.client.post(
            reverse("leaves:vacations"),
            {"start_date": "2026-12-14", "end_date": "2026-12-16", "reason": "Exacto"},
        )
        self.assertEqual(ok.status_code, 302)
        req = LeaveRequest.objects.get(employee=self.employee)
        self.assertEqual(req.days_requested, 2)

        # Un permiso traslapado en las mismas fechas debe rechazarse.
        overlap = self.client.post(
            reverse("leaves:permits"),
            {
                "permit_type": "PERSONAL",
                "start_date": "2026-12-16",
                "end_date": "2026-12-16",
                "reason": "Traslape",
            },
        )
        self.assertEqual(overlap.status_code, 400)
        self.assertEqual(LeaveRequest.objects.count(), 1)

    def test_management_command_and_injected_notifier_dip(self):
        call_command(
            "vacation_balance",
            employee=self.employee.employee_number,
            days=6,
            actor=self.hr.user.email,
            note="Carga inicial por comando",
            verbosity=0,
        )
        balance = VacationBalance.objects.get(employee=self.employee)
        self.assertEqual(balance.available_days, 6)

        self.client.force_login(self.employee.user)
        self.client.post(
            reverse("leaves:vacations"),
            {"start_date": "2026-12-14", "end_date": "2026-12-14", "reason": "Un día"},
        )
        req = LeaveRequest.objects.get(employee=self.employee)

        fake_notifier = FakeNotifier()
        decide_leave_request(
            req.pk, DecisionCommand(DecisionChoice.APPROVE), actor_user=self.boss.user, notifier=fake_notifier
        )
        self.assertEqual(fake_notifier.calls, [])

        decide_leave_request(
            req.pk,
            DecisionCommand(DecisionChoice.APPROVE, "OK"),
            actor_user=self.director.user,
            notifier=fake_notifier,
        )
        self.assertEqual(
            fake_notifier.calls,
            [(req.pk, NotificationEvent.APPROVED, self.director.user.pk, "OK")],
        )

    def test_pending_cancellation_releases_balance_and_allows_resubmitting_same_dates(self):
        self._grant_days(self.employee, 5)
        self.client.force_login(self.employee.user)
        self.client.post(
            reverse("leaves:vacations"),
            {"start_date": "2026-12-14", "end_date": "2026-12-15", "reason": "Intento 1"},
        )
        req = LeaveRequest.objects.get(employee=self.employee)
        balance = VacationBalance.objects.get(employee=self.employee)
        self.assertEqual((balance.available_days, balance.reserved_days, balance.used_days), (3, 2, 0))

        resp = self.client.post(
            reverse("leaves:detail", args=[req.pk]),
            {"action": "cancel", "reason": "Reprogramar"},
        )
        self.assertEqual(resp.status_code, 302)
        balance.refresh_from_db()
        self.assertEqual((balance.available_days, balance.reserved_days, balance.used_days), (5, 0, 0))
        self.assertEqual(HrNotification.objects.count(), 0)

        # Al haberse cancelado, se pueden volver a solicitar exactamente las mismas fechas.
        resubmit = self.client.post(
            reverse("leaves:vacations"),
            {"start_date": "2026-12-14", "end_date": "2026-12-15", "reason": "Intento 2"},
        )
        self.assertEqual(resubmit.status_code, 302)
        self.assertEqual(LeaveRequest.objects.filter(employee=self.employee).count(), 2)

