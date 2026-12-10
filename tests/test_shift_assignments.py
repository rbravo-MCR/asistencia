from datetime import date, timedelta

from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from apps.departments.models import Department
from apps.employees.models import Employee
from apps.identity.models import User
from apps.planning.models import ShiftAssignment


class WeeklyAssignmentsTests(TestCase):
    monday = date(2026, 11, 23)

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin@example.invalid", "Prueba-local-turnos")
        cls.employee = Employee.objects.create(
            user=User.objects.create_user("ana@example.invalid"),
            department=Department.objects.create(name="Atención a Clientes"),
            employee_number="T01",
            first_name="Ana",
            last_name="Prueba",
            category="ADMINISTRATIVE",
            hired_at=date(2026, 1, 1),
        )

    def setUp(self):
        self.client.force_login(self.admin)

    def save(self, day, data):
        url = reverse("planning:save_day", args=[self.employee.pk, day.isoformat()])
        return self.client.post(url, data)

    def test_week_of_mixed_assignments_and_a_guard(self):
        for offset in range(6):
            day = self.monday + timedelta(days=offset)
            data = {"modality": "ONSITE" if offset < 3 else "HOME_OFFICE"}
            if offset == 5:
                data = {"modality": "", "on_call": "on"}
            self.assertEqual(self.save(day, data).status_code, 302)
        assignments = ShiftAssignment.objects.filter(employee=self.employee)
        self.assertEqual(assignments.filter(modality="ONSITE").count(), 3)
        self.assertEqual(assignments.filter(modality="HOME_OFFICE").count(), 3)
        self.assertEqual(assignments.filter(on_call=True).count(), 1)
        saturday = self.monday + timedelta(days=5)
        self.save(saturday, {"modality": "ONSITE", "on_call": "on"})
        self.save(saturday, {"modality": "ONSITE", "on_call": "on"})
        self.assertEqual(assignments.count(), 6)
        self.assertEqual(assignments.get(date=saturday).modality, "ONSITE")
        self.assertTrue(assignments.get(date=saturday).on_call)
        self.assertEqual(self.save(saturday, {}).status_code, 400)
        self.assertEqual(assignments.count(), 6)
        self.save(saturday, {"modality": ""})
        self.assertEqual(assignments.count(), 5)

    def test_department_restrictions_validated_at_save(self):
        self.employee.department = Department.objects.create(name="Sistemas")
        self.employee.save()
        for data in ({"modality": "HOME_OFFICE"}, {"modality": "ONSITE", "on_call": "on"}):
            self.assertEqual(self.save(self.monday, data).status_code, 400)
        self.assertFalse(ShiftAssignment.objects.exists())
        self.assertEqual(self.save(self.monday, {"modality": "ONSITE"}).status_code, 302)

    def test_requires_login_permission_and_employee_scope(self):
        url = reverse("planning:week")
        self.client.logout()
        self.assertRedirects(self.client.get(url), f"/login/?next={url}")
        outsider = User.objects.create_user("otro@example.invalid")
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(url).status_code, 403)
        outsider.user_permissions.add(Permission.objects.get(codename="assign_shifts"))
        self.assertEqual(self.save(self.monday, {"modality": "ONSITE"}).status_code, 404)
        self.assertFalse(ShiftAssignment.objects.exists())
