from datetime import date, datetime, time, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from apps.attendance.models import Punch, WorkCenter
from apps.departments.models import Department, DepartmentSupervisor
from apps.employees.models import Employee
from apps.identity.models import User
from apps.planning.models import ShiftAssignment, ShiftSlot


class IncidentTests(TestCase):
    day = date(2026, 12, 7)
    tz = ZoneInfo("America/Merida")
    url = "/asistencia/justificaciones/"

    @classmethod
    def setUpTestData(cls):
        dept = Department.objects.create(name="Reservas")
        cls.boss = cls.worker("jefe", dept)
        cls.worker_record = cls.worker("persona", dept, manager=cls.boss)
        cls.outsider = cls.worker("otro", dept)
        cls.slot = ShiftSlot.objects.create(
            label="Diurno", date=cls.day, start=time(8), end=time(17)
        )
        cls.shift = ShiftAssignment.objects.create(
            employee=cls.worker_record, date=cls.day, slot=cls.slot, modality="HOME_OFFICE"
        )

    @classmethod
    def worker(cls, name, dept, **fields):
        return Employee.objects.create(
            user=User.objects.create_user(f"{name}@example.invalid"),
            department=dept,
            employee_number=name.upper(),
            first_name=name,
            last_name="Prueba",
            category=fields.pop("category", "OPERATIONAL"),
            hired_at=cls.day,
            **fields,
        )

    def setUp(self):
        self.client.force_login(self.worker_record.user)

    def at(self, hour, minute=0, offset=0):
        return datetime.combine(self.day + timedelta(days=offset), time(hour, minute), self.tz)

    def detail(self, kind):
        return f"{self.url}{self.worker_record.pk}/{self.day}/{kind}/"

    def entry(self, hour, minute=0):
        return Punch.objects.create(
            employee=self.worker_record,
            date=self.day,
            slot=self.shift.slot,
            modality=self.shift.modality,
            on_call=self.shift.on_call,
            kind=Punch.Kind.IN,
            occurred_at=self.at(hour, minute),
        )

    def test_missing_entry_only_after_end_of_shift(self):
        with patch("django.utils.timezone.now", return_value=self.at(16, 59)):
            self.assertNotContains(self.client.get(self.url), "Falta")
        with patch("django.utils.timezone.now", return_value=self.at(17, 1)):
            self.assertContains(self.client.get(self.url), "Falta")
            self.assertNotContains(self.client.get(self.url), "Salida sin registro")

    def test_overnight_and_original_schedule_drive_missing_exit(self):
        night = ShiftSlot.objects.create(
            label="Nocturno", date=self.day, start=time(22), end=time(6)
        )
        self.shift.slot = night
        self.shift.save(update_fields=["slot"])
        self.entry(22)
        self.shift.delete()
        with patch("django.utils.timezone.now", return_value=self.at(5, 59, offset=1)):
            self.assertNotContains(self.client.get(self.url), "Salida sin registro")
        with patch("django.utils.timezone.now", return_value=self.at(6, 1, offset=1)):
            self.assertContains(self.client.get(self.url), "Salida sin registro")

    def test_administrative_cutoff_preserves_recorded_entry(self):
        Employee.objects.filter(pk=self.worker_record.pk).update(category="ADMINISTRATIVE")
        center = WorkCenter.objects.create(name="Centro de prueba", latitude=21, longitude=-89)
        self.shift.modality = "ONSITE"
        self.shift.save(update_fields=["modality"])
        punch = Punch.objects.create(
            employee=self.worker_record,
            date=self.day,
            slot=self.slot,
            modality="ONSITE",
            kind="IN",
            occurred_at=self.at(8, 29),
            center=center,
            accuracy_m=3,
            distance_m=0,
        )
        with patch("django.utils.timezone.now", return_value=self.at(9)):
            self.assertContains(self.client.get(self.url), "Retardo")
            punch.occurred_at = self.at(8, 30)
            punch.save(update_fields=["occurred_at"])
            response = self.client.get(self.detail("ABSENCE"))
            self.assertContains(response, "Falta")
            self.assertContains(response, "08:30")
        self.assertEqual(Punch.objects.get(pk=punch.pk).occurred_at, self.at(8, 30))

    def test_employee_submits_and_only_designated_boss_resolves_once(self):
        punch = self.entry(8, 10)
        url = self.detail("LATE")
        with patch("django.utils.timezone.now", return_value=self.at(9)):
            self.assertEqual(
                self.client.post(url, {"reason": "Falla en la conexión"}).status_code, 302
            )
            self.assertContains(self.client.get(url), "Pendiente de revisión")
            self.assertEqual(self.client.post(url, {"reason": "Sobrescribir"}).status_code, 409)
        self.client.force_login(self.outsider.user)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {"decision": "APPROVED"}).status_code, 404)
        self.client.force_login(self.boss.user)
        self.assertContains(self.client.get(url), "Falla en la conexión")
        self.assertEqual(self.client.post(url, {"decision": "APPROVED"}).status_code, 302)
        self.assertEqual(
            self.client.post(url, {"decision": "REJECTED", "note": "Otra razón"}).status_code, 409
        )
        self.client.force_login(self.worker_record.user)
        self.assertContains(self.client.get(url), "Justificada")
        self.assertEqual(Punch.objects.get(pk=punch.pk).occurred_at, self.at(8, 10))

    def test_department_supervisor_can_review_department_without_direct_manager(self):
        Employee.objects.filter(pk=self.worker_record.pk).update(manager=None)
        supervisor = self.outsider
        supervisor.user.groups.add(Group.objects.create(name="Jefe de departamento"))
        DepartmentSupervisor.objects.create(
            employee=supervisor,
            department=supervisor.department,
            assigned_by=supervisor.user,
        )
        self.entry(8, 5)
        url = self.detail("LATE")
        with patch("django.utils.timezone.now", return_value=self.at(9)):
            self.assertEqual(self.client.post(url, {"reason": "Prueba de motivo"}).status_code, 302)
            self.client.force_login(supervisor.user)
            self.assertContains(self.client.get(self.url, {"scope": "team"}), "persona Prueba")
            self.assertEqual(self.client.post(url, {"decision": "REJECTED"}).status_code, 400)
            self.assertEqual(
                self.client.post(url, {"decision": "REJECTED", "note": "Sin sustento"}).status_code,
                302,
            )
        self.assertContains(self.client.get(url), "Rechazada")

    def test_shift_changes_cover_both_editors_and_ignore_duplicates(self):
        admin = User.objects.create_superuser("audit@example.invalid", "test-password")
        self.client.force_login(admin)
        new_slot = ShiftSlot.objects.create(
            label="Turno movido", date=self.day, start=time(9), end=time(16)
        )
        move = reverse("planning:assign_slot", args=[new_slot.pk])
        payload = {"employee": self.worker_record.pk, "previous": self.slot.pk}
        self.assertEqual(self.client.post(move, payload).status_code, 302)
        self.assertEqual(self.client.post(move, payload).status_code, 302)
        save = reverse("planning:save_day", args=[self.worker_record.pk, self.day.isoformat()])
        self.assertEqual(self.client.post(save, {"modality": ""}).status_code, 302)
        response = self.client.get("/turnos/cambios/")
        self.assertContains(response, "Turno movido")
        self.assertContains(response, "Registrado por audit@example.invalid", count=2)
        self.assertContains(response, "Sin turno")

    def test_submitted_absence_keeps_the_shift_when_planning_changes(self):
        url = self.detail("ABSENCE")
        with patch("django.utils.timezone.now", return_value=self.at(17, 1)):
            self.assertEqual(self.client.post(url, {"reason": "Avisé a mi jefe"}).status_code, 302)
            self.shift.delete()
            response = self.client.get(self.url)
            self.assertContains(response, "Pendiente de revisión")
            self.assertContains(self.client.get(url), "Diurno")

    def test_boss_can_see_exit_recorded_after_justification_was_sent(self):
        self.entry(8)
        url = self.detail("MISSING_EXIT")
        with patch("django.utils.timezone.now", return_value=self.at(17, 5)):
            self.assertEqual(self.client.post(url, {"reason": "Me faltó marcar"}).status_code, 302)
        Punch.objects.create(
            employee=self.worker_record,
            date=self.day,
            slot=self.slot,
            modality="HOME_OFFICE",
            kind=Punch.Kind.OUT,
            occurred_at=self.at(17, 10),
        )
        self.client.force_login(self.boss.user)
        response = self.client.get(url)
        self.assertContains(response, "17:10")
        self.assertContains(response, "Al enviar el motivo aún no había salida registrada.")
