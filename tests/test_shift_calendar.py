from datetime import date, time, timedelta

from django.contrib.auth.models import Permission
from django.test import Client, TestCase
from django.urls import reverse

from apps.departments.models import Department
from apps.employees.models import Employee
from apps.identity.models import User
from apps.planning.models import ShiftAssignment, ShiftSlot


class CalendarTests(TestCase):
    day = date(2026, 11, 23)

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("calendar@example.invalid", "test-password")
        cls.employee = Employee.objects.create(
            user=User.objects.create_user("empleado@example.invalid"),
            department=Department.objects.create(name="Reservas"),
            employee_number="E1",
            first_name="Luz",
            last_name="Prueba",
            category="OPERATIONAL",
            hired_at=cls.day,
        )
        cls.first = ShiftSlot.objects.create(
            label="Mañana", date=cls.day, start=time(8), end=time(17)
        )
        cls.second = ShiftSlot.objects.create(
            label="Noche", date=cls.day, start=time(22), end=time(6)
        )

    def setUp(self):
        self.client.force_login(self.admin)

    def assign(self, slot, previous=""):
        return self.client.post(
            reverse("planning:assign_slot", args=[slot.pk]),
            {
                "employee": self.employee.pk,
                "previous": previous,
            },
        )

    def test_drop_preserves_daily_policy_and_is_idempotent(self):
        item = ShiftAssignment.objects.create(
            employee=self.employee, date=self.day, modality="HOME_OFFICE", on_call=True
        )
        self.assertEqual(self.assign(self.first).status_code, 302)
        self.assertEqual(self.assign(self.first).status_code, 302)
        item.refresh_from_db()
        self.assertEqual(
            (item.slot, item.modality, item.on_call), (self.first, "HOME_OFFICE", True)
        )
        self.assertEqual(ShiftAssignment.objects.count(), 1)
        self.assign(self.second, self.first.pk)
        self.assign(self.first)  # A stale calendar cannot overwrite the move.
        item.refresh_from_db()
        self.assertEqual(item.slot, self.second)

    def test_overnight_conflict_preserves_both_days(self):
        tomorrow = self.day + timedelta(days=1)
        early = ShiftSlot.objects.create(
            label="Apertura", date=tomorrow, start=time(5), end=time(9)
        )
        ShiftAssignment.objects.create(
            employee=self.employee, date=self.day, modality="HOME_OFFICE"
        )
        self.assign(self.second)
        self.assertTrue(ShiftAssignment.objects.filter(slot=self.second).exists())
        self.assign(early)
        self.assertFalse(ShiftAssignment.objects.filter(date=tomorrow).exists())

    def test_calendar_and_assignments_respect_employee_scope(self):
        self.assign(self.first)
        other = User.objects.create_user("otro@example.invalid")
        self.client = Client()  # Independent session, including its message storage.
        self.client.force_login(other)
        self.assertEqual(self.assign(self.first).status_code, 403)
        other.user_permissions.add(Permission.objects.get(codename="assign_shifts"))
        response = self.client.get(reverse("planning:week"), {"week": self.day})
        self.assertNotContains(response, self.employee.full_name)
        self.assertEqual(self.assign(self.first).status_code, 404)

    def test_employee_editor_places_daily_assignment_in_selected_slot(self):
        item = ShiftAssignment.objects.create(
            employee=self.employee, date=self.day, modality="ONSITE"
        )
        save = reverse("planning:save_day", args=[self.employee.pk, self.day.isoformat()])
        response = self.client.post(save, {"modality": "HOME_OFFICE", "slot": self.second.pk})
        self.assertEqual(response.status_code, 302)
        item.refresh_from_db()
        self.assertEqual(item.slot_id, self.second.pk)
        self.client.post(save, {"modality": "HOME_OFFICE"})  # Older editor: keep the slot.
        item.refresh_from_db()
        self.assertEqual(item.slot_id, self.second.pk)

    def test_employee_editor_rejects_wrong_day_and_overnight_overlap(self):
        ShiftAssignment.objects.create(
            employee=self.employee, date=self.day, modality="HOME_OFFICE"
        )
        self.assign(self.second)
        self.assertTrue(ShiftAssignment.objects.filter(slot=self.second).exists())
        tomorrow = self.day + timedelta(days=1)
        early = ShiftSlot.objects.create(
            label="Apertura", date=tomorrow, start=time(5), end=time(9)
        )
        save = reverse("planning:save_day", args=[self.employee.pk, tomorrow.isoformat()])
        for slot in (self.first, early):
            with self.subTest(slot=slot.label):
                response = self.client.post(save, {"modality": "HOME_OFFICE", "slot": slot.pk})
                self.assertEqual(response.status_code, 400)
        self.assertFalse(ShiftAssignment.objects.filter(date=tomorrow).exists())

    def test_ordinary_onsite_automatically_gets_8_to_17_on_weekdays(self):
        for offset in range(5):
            day = self.day + timedelta(days=offset)
            url = reverse("planning:save_day", args=[self.employee.pk, day.isoformat()])
            self.assertEqual(self.client.post(url, {"modality": "ONSITE"}).status_code, 302)
            item = ShiftAssignment.objects.get(employee=self.employee, date=day)
            self.assertIsNotNone(item.slot)
            self.assertEqual((item.slot.start, item.slot.end), (time(8), time(17)))
        saturday = self.day + timedelta(days=5)
        url = reverse("planning:save_day", args=[self.employee.pk, saturday.isoformat()])
        self.assertEqual(self.client.post(url, {"modality": "ONSITE"}).status_code, 400)
        self.assertFalse(ShiftAssignment.objects.filter(date=saturday).exists())
