from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from django.test import TestCase
from django.urls import reverse

from apps.attendance.models import IncidentKind, Punch, WorkCenter
from apps.attendance.services.incidents import detect_incidents
from apps.core.models import OperationalPolicy
from apps.departments.models import Department
from apps.employees.models import Employee
from apps.identity.models import User
from apps.leaves.models import Holiday
from apps.planning.models import ShiftAssignment, ShiftSlot
from apps.planning.scheduling import ordinary_onsite_window


class OperationalConfigurationTests(TestCase):
    tz = ZoneInfo("America/Merida")

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin-cfg@example.invalid", "StrongPass-2026!")
        cls.regular = User.objects.create_user("user-cfg@example.invalid", "StrongPass-2026!")
        cls.dept = Department.objects.create(name="Administración")
        cls.employee = Employee.objects.create(
            user=cls.regular,
            department=cls.dept,
            employee_number="CFG-001",
            first_name="Laura",
            last_name="Admin",
            category="ADMINISTRATIVE",
            hired_at=date(2025, 1, 1),
        )

    def test_only_superuser_can_access_configuration(self):
        url = reverse("core:configuration")
        self.client.force_login(self.regular)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"section": "policies"}).status_code, 403)

    def test_updating_operational_policy_governs_scheduling_and_incident_cutoff(self):
        url = reverse("core:configuration")
        self.client.force_login(self.admin)

        # Validación de horas inconsistentes -> 400.
        bad = self.client.post(
            url,
            {
                "section": "policies",
                "ordinary_onsite_start": "09:00",
                "ordinary_onsite_end": "08:00",
                "administrative_absence_cutoff": "09:15",
                "pin_max_attempts": 3,
                "pin_lock_minutes": 10,
                "default_center_radius_m": 15,
                "default_center_max_accuracy_m": 12,
            },
        )
        self.assertEqual(bad.status_code, 400)

        # Actualización válida -> aplica en vivo.
        ok = self.client.post(
            url,
            {
                "section": "policies",
                "ordinary_onsite_start": "09:00",
                "ordinary_onsite_end": "18:00",
                "administrative_absence_cutoff": "09:15",
                "pin_max_attempts": 3,
                "pin_lock_minutes": 10,
                "default_center_radius_m": 15,
                "default_center_max_accuracy_m": 12,
            },
        )
        self.assertEqual(ok.status_code, 302)
        policy = OperationalPolicy.objects.get(pk=1)
        self.assertEqual(policy.updated_by, self.admin)
        self.assertEqual(ordinary_onsite_window(), (time(9, 0), time(18, 0)))

        # Verifica que detect_incidents usa el nuevo corte administrativo de las 09:15.
        day = date(2026, 12, 7)
        slot = ShiftSlot.objects.create(label="Presencial", date=day, start=time(9, 0), end=time(18, 0))
        ShiftAssignment.objects.create(
            employee=self.employee, date=day, slot=slot, modality="ONSITE"
        )
        center = WorkCenter.objects.create(name="Oficina", latitude=21.0, longitude=-89.6)
        Punch.objects.create(
            employee=self.employee,
            date=day,
            slot=slot,
            modality="ONSITE",
            kind=Punch.Kind.IN,
            occurred_at=datetime(2026, 12, 7, 9, 16, tzinfo=self.tz),
            center=center,
            distance_m=1.0,
            accuracy_m=3.0,
        )
        detected = list(
            detect_incidents([self.employee], day, day, datetime(2026, 12, 7, 10, 0, tzinfo=self.tz))
        )
        self.assertEqual(len(detected), 1)
        self.assertEqual(detected[0].kind, IncidentKind.ABSENCE)

    def test_holiday_and_work_center_management(self):
        url = reverse("core:configuration")
        self.client.force_login(self.admin)

        resp = self.client.post(
            url,
            {"section": "holidays", "date": "2026-12-25", "name": "Navidad"},
        )
        self.assertEqual(resp.status_code, 302)
        holiday = Holiday.objects.get(date=date(2026, 12, 25))
        self.assertTrue(holiday.is_active)

        toggle = self.client.post(reverse("core:toggle_holiday", args=[holiday.pk]))
        self.assertEqual(toggle.status_code, 302)
        holiday.refresh_from_db()
        self.assertFalse(holiday.is_active)

        center_resp = self.client.post(
            url,
            {
                "section": "centers",
                "name": "Aeropuerto Mérida",
                "latitude": 20.937,
                "longitude": -89.657,
                "radius_m": 25,
                "max_accuracy_m": 15,
            },
        )
        self.assertEqual(center_resp.status_code, 302)
        center = WorkCenter.objects.get(name="Aeropuerto Mérida")
        self.assertTrue(center.is_active)

        toggle_center = self.client.post(reverse("core:toggle_center", args=[center.pk]))
        self.assertEqual(toggle_center.status_code, 302)
        center.refresh_from_db()
        self.assertFalse(center.is_active)
