from datetime import date, datetime, time, timedelta
from io import StringIO
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.apps import apps
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from apps.attendance_credentials.models import AttendanceCredential
from apps.attendance_credentials.services.hash_pin import hash_pin
from apps.attendance_credentials.services.pin_lookup import build_pin_lookup
from apps.departments.models import Department
from apps.employees.models import Employee
from apps.identity.models import User
from apps.planning.models import ShiftAssignment, ShiftSlot


class AttendanceTests(TestCase):
    day = date(2026, 12, 7)
    pin = "0123"
    url = "/asistencia/"
    tz = ZoneInfo("America/Merida")

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("attendance@example.invalid")
        cls.employee = Employee.objects.create(
            user=cls.user,
            department=Department.objects.create(name="Reservas"),
            employee_number="ATT-1",
            first_name="Luz",
            last_name="Prueba",
            category="OPERATIONAL",
            hired_at=cls.day,
        )
        AttendanceCredential.objects.create(
            employee=cls.employee, pin_hash=hash_pin(cls.pin), pin_lookup=build_pin_lookup(cls.pin)
        )

    def setUp(self):
        self.client.force_login(self.user)

    def assign(self, modality="HOME_OFFICE", start=time(8), end=time(17), day=None):
        day = day or self.day
        slot = ShiftSlot.objects.create(label="Jornada de prueba", date=day, start=start, end=end)
        return ShiftAssignment.objects.create(
            employee=self.employee, date=day, slot=slot, modality=modality
        )

    def punch(self, kind, hour, *, minute=0, offset=0, **data):
        instant = datetime.combine(self.day + timedelta(days=offset), time(hour, minute), self.tz)
        with patch("django.utils.timezone.now", return_value=instant):
            return self.client.post(
                self.url,
                {"kind": kind, "pin": self.pin, "date": self.day.isoformat(), **data},
            )

    def punches(self):
        return apps.get_model("attendance", "Punch").objects.filter(employee=self.employee)

    def test_home_office_entry_and_exit_are_visible_in_own_history(self):
        self.assign()
        self.assertEqual(self.punch("IN", 8).status_code, 302)
        self.assertEqual(self.punch("OUT", 17).status_code, 302)
        self.assertEqual(self.punches().count(), 2)
        self.assertFalse(self.punches().exclude(center=None, distance_m=None, accuracy_m=None))
        self.assertContains(self.client.get(self.url), "Home Office")
        self.assertContains(self.client.get(self.url), "17:00")
        self.client.force_login(User.objects.create_user("other-attendance@example.invalid"))
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.punch("IN", 8).status_code, 403)

    def test_duplicate_reuses_original_timestamp_and_exit_requires_entry(self):
        self.assign()
        self.assertEqual(self.punch("OUT", 8).status_code, 400)
        self.assertEqual(self.punch("IN", 8).status_code, 302)
        self.assertEqual(self.punch("IN", 9).status_code, 302)
        self.assertEqual(self.punches().count(), 1)
        self.assertEqual(
            self.punches().get().occurred_at, datetime.combine(self.day, time(8), self.tz)
        )

    def test_overnight_exit_keeps_start_day_after_assignment_is_removed(self):
        original = self.assign(start=time(22), end=time(6))
        self.assertEqual(self.punch("IN", 22).status_code, 302)
        original.delete()
        self.assign(day=self.day + timedelta(days=1))
        self.assertEqual(self.punch("OUT", 6, offset=1).status_code, 302)
        exit_punch = self.punches().get(kind="OUT")
        self.assertEqual(exit_punch.date, self.day)
        self.assertEqual(
            exit_punch.occurred_at, datetime.combine(self.day + timedelta(days=1), time(6), self.tz)
        )

    def test_onsite_requires_authorized_center_and_accurate_gps(self):
        self.assign("ONSITE")
        self.assertEqual(self.punch("IN", 8).status_code, 400)
        center = apps.get_model("attendance", "WorkCenter").objects.create(
            name="Centro de prueba", latitude=21.0, longitude=-89.0
        )
        position = {"center": center.pk, "latitude": 21, "longitude": -89, "accuracy": 3}
        self.assertEqual(self.punch("IN", 8, **position).status_code, 400)
        center.employees.add(self.employee)
        for update in ({"accuracy": 11}, {"latitude": 21.001}, {"latitude": "NaN"}):
            with self.subTest(update=update):
                self.assertEqual(self.punch("IN", 8, **(position | update)).status_code, 400)
        self.assertFalse(self.punches().exists())
        self.assertEqual(self.punch("IN", 8, **position).status_code, 302)
        self.assertEqual(self.punch("OUT", 17, **position).status_code, 302)
        for punch in self.punches():
            self.assertEqual((punch.center, punch.distance_m, punch.accuracy_m), (center, 0, 3))

    def test_pin_lockout_applies_to_correct_pin_and_expires(self):
        self.assign()
        with self.settings(ATTENDANCE_PIN_MAX_ATTEMPTS=2):
            for _ in range(2):
                self.assertEqual(self.punch("IN", 8, pin="9999").status_code, 400)
            self.assertEqual(self.punch("IN", 8).status_code, 400)
            self.assertEqual(self.punch("IN", 8, minute=16).status_code, 302)
        self.assertEqual(
            AttendanceCredential.objects.get(employee=self.employee).failed_attempts, 0
        )

    def test_exempt_employee_cannot_punch(self):
        self.assign()
        Employee.objects.filter(pk=self.employee.pk).update(
            requires_attendance=False, attendance_exemption_reason="Exención de prueba"
        )
        self.assertEqual(self.punch("IN", 8).status_code, 403)

    def test_center_command_configures_and_revokes_authorization(self):
        def configure(*args):
            return call_command("attendance_center", "Centro de prueba", *args, stdout=StringIO())

        configure("--latitude=21", "--longitude=-89", "--authorize=ATT-1", "--radius=20")
        center = self.employee.attendance_centers.get()
        self.assertEqual((center.radius_m, center.max_accuracy_m), (20, 10))
        with self.assertRaises(CommandError):
            configure("--revoke=ATT-1", "--authorize=DESCONOCIDO")
        self.assertTrue(self.employee.attendance_centers.exists())
        configure("--revoke=ATT-1")
        self.assertFalse(self.employee.attendance_centers.exists())
