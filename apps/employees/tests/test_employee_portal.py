from datetime import date

from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.departments.models import Department, DepartmentSupervisor
from apps.employees.models import Employee
from apps.identity.models import User
from apps.planning.models import ShiftAssignment
from apps.positions.models import Position


class EmployeePortalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_roles", verbosity=0)
        cls.hr = User.objects.create_user("rh@example.invalid")
        cls.hr.groups.add(Group.objects.get(name="Recursos Humanos"))
        cls.department = Department.objects.create(name="Reservas")
        cls.position = Position.objects.get(name="Agente")
        cls.data = {
            "first_name": "Ana María",
            "last_name": "Prueba López",
            "birth_date": "1992-03-05",
            "hired_at": "2026-11-01",
            "address": "Calle de prueba",
            "rfc": "PULA920305AA1",
            "mobile": "9991234567",
            "nss": "00123456789",
            "bank": "Banco de prueba",
            "clabe": "032180000118359719",
            "email": "ANA@example.invalid",
            "department": cls.department.pk,
            "position": cls.position.pk,
            "manager": "",
            "category": "OPERATIONAL",
        }

    def setUp(self):
        self.client.force_login(self.hr)

    def create_employee(self):
        response = self.client.post(reverse("employees:create"), self.data)
        self.assertEqual(
            response.status_code, 302, response.context and response.context["form"].errors
        )
        return Employee.objects.get(user__email="ana@example.invalid")

    def test_crud_preserves_identity_dates_and_shift_history(self):
        employee = self.create_employee()
        detail = reverse("employees:detail", args=[employee.pk])
        response = self.client.get(detail)
        self.assertContains(response, "PIN inicial")
        self.assertNotContains(self.client.get(detail), "PIN inicial")
        self.assertContains(response, "05/03/1992")
        self.assertContains(response, "01/11/2026")
        self.assertNotContains(response, employee.clabe)
        self.assertEqual(employee.nss, self.data["nss"])
        self.assertEqual(employee.clabe, self.data["clabe"])
        self.assertEqual(employee.position, self.position)
        self.assertEqual(employee.rfc, self.data["rfc"])
        directory = self.client.get(reverse("employees:list"), {"q": "María Prueba"})
        self.assertContains(directory, employee.full_name)
        self.assertNotContains(directory, employee.nss)
        edit = reverse("employees:edit", args=[employee.pk])
        self.assertContains(self.client.get(edit), "1992-03-05")
        self.client.post(
            edit, {**self.data, "email": "nueva@example.invalid", "birth_date": "1991-12-10"}
        )
        employee.refresh_from_db()
        self.assertEqual(employee.user.email, "nueva@example.invalid")
        self.assertEqual(employee.birth_date, date(1991, 12, 10))
        self.assertEqual(employee.hired_at, date(2026, 11, 1))
        self.assertTrue(employee.user.check_password("123456"))
        shift = ShiftAssignment.objects.create(
            employee=employee, date=employee.hired_at, modality="ONSITE"
        )
        baja = reverse("employees:deactivate", args=[employee.pk])
        self.assertContains(self.client.get(baja), "Confirmar baja")
        self.assertTrue(Employee.objects.get(pk=employee.pk).is_active)
        self.assertRedirects(self.client.post(baja), detail)
        employee.refresh_from_db()
        self.assertFalse(employee.is_active)
        self.assertFalse(employee.user.is_active)
        self.assertFalse(employee.attendance_credential.is_active)
        self.assertTrue(ShiftAssignment.objects.filter(pk=shift.pk).exists())

    def test_first_access_uses_provisional_then_accepts_six_characters(self):
        create = reverse("employees:create")
        self.assertNotContains(self.client.get(create), 'name="password"')
        self.assertEqual(
            self.client.post(create, {**self.data, "password": "ignorada"}).status_code, 302
        )
        employee = Employee.objects.get(user__email="ana@example.invalid")
        pin_hash = employee.attendance_credential.pin_hash
        self.client.logout()
        response = self.client.post(
            reverse("login"),
            {
                "username": employee.user.email,
                "password": "123456",
            },
        )
        change = reverse("first_password")
        self.assertRedirects(response, change)
        self.assertRedirects(self.client.get(reverse("dashboard")), change)
        for password, confirmation in (
            ("12345", "12345"),
            ("123456", "123456"),
            ("456789", "456788"),
        ):
            response = self.client.post(
                change, {"password": password, "confirmation": confirmation}
            )
            self.assertTrue(response.context["form"].errors)
        self.assertRedirects(
            self.client.post(
                change,
                {
                    "password": "456789",
                    "confirmation": "456789",
                },
            ),
            reverse("dashboard"),
        )
        self.client.logout()
        self.assertFalse(self.client.login(email=employee.user.email, password="123456"))
        self.assertTrue(self.client.login(email=employee.user.email, password="456789"))
        self.assertRedirects(self.client.get(change), reverse("dashboard"))
        employee.refresh_from_db()
        self.assertEqual(employee.attendance_credential.pin_hash, pin_hash)

    def test_invalid_dates_clabe_and_identifiers(self):
        invalid = {
            **self.data,
            "birth_date": "2099-01-01",
            "clabe": "032180000118359718",
            "nss": "ABC",
            "rfc": "123",
            "mobile": "ABC",
        }
        form = self.client.post(reverse("employees:create"), invalid).context["form"]
        self.assertTrue(
            {"birth_date", "hired_at", "rfc", "nss", "clabe", "mobile"} <= set(form.errors)
        )
        self.assertFalse(Employee.objects.exists())
        self.create_employee()
        form = self.client.post(reverse("employees:create"), self.data).context["form"]
        self.assertTrue({"email", "rfc", "nss"} <= set(form.errors))
        self.assertEqual(Employee.objects.count(), 1)

    def test_legacy_employee_and_manager_cycle(self):
        employee = self.create_employee()
        head = Employee.objects.create(
            user=User.objects.create_user("jefe@example.invalid"),
            employee_number="TEST-02",
            first_name="Luz",
            last_name="Prueba",
            category="OPERATIONAL",
            department=self.department,
            hired_at=date(2020, 1, 1),
        )
        response = self.client.post(
            reverse("employees:edit", args=[employee.pk]),
            {
                **self.data,
                "manager": head.pk,
            },
        )
        self.assertEqual(response.status_code, 302)
        form = self.client.post(
            reverse("employees:edit", args=[head.pk]),
            {
                "first_name": "Luz",
                "last_name": "Prueba",
                "email": head.user.email,
                "category": "OPERATIONAL",
                "department": self.department.pk,
                "hired_at": "2020-01-01",
                "manager": employee.pk,
            },
        ).context["form"]
        self.assertEqual(set(form.errors), {"manager"})
        self.assertContains(
            self.client.get(reverse("employees:detail", args=[head.pk])), "Pendiente"
        )

    def test_manager_cannot_read_private_data_or_edit_via_direct_url(self):
        employee = self.create_employee()
        manager = User.objects.create_user("jefe@example.invalid")
        supervisor = Employee.objects.create(
            user=manager,
            employee_number="TEST-03",
            first_name="Luz",
            last_name="Prueba",
            category="OPERATIONAL",
            department=self.department,
            hired_at=date(2020, 1, 1),
        )
        manager.groups.add(Group.objects.get(name="Jefe de departamento"))
        manager.user_permissions.add(Permission.objects.get(codename="view_employee"))
        DepartmentSupervisor.objects.create(
            employee=supervisor, department=self.department, assigned_by=self.hr
        )
        self.client.force_login(manager)
        response = self.client.get(reverse("employees:detail", args=[employee.pk]))
        self.assertContains(response, employee.full_name)
        for value in (employee.nss, employee.rfc, employee.bank, employee.address, "05/03/1992"):
            self.assertNotContains(response, value)
        for name in ("edit", "deactivate"):
            self.assertEqual(
                self.client.post(reverse(f"employees:{name}", args=[employee.pk])).status_code, 403
            )
        self.assertEqual(self.client.get(reverse("employees:create")).status_code, 403)
