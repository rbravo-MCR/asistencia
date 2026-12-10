from datetime import date

from django.contrib.auth.models import AnonymousUser, Group
from django.test import TestCase

from apps.access_control.policies.employee_access import (
    get_accessible_employees,
)
from apps.departments.models import Department, DepartmentSupervisor
from apps.employees.models import Employee
from apps.identity.models import User


class EmployeeAccessTests(TestCase):
    def setUp(self):
        self.technology = Department.objects.create(name="Tecnología")
        self.finance = Department.objects.create(name="Finanzas")

        self.manager_user = User.objects.create_user(
            email="manager@example.com",
            password="TestPassword-2026!",
        )

        self.colleague_user = User.objects.create_user(
            email="colleague@example.com",
            password="TestPassword-2026!",
        )

        self.finance_user = User.objects.create_user(
            email="finance@example.com",
            password="TestPassword-2026!",
        )

        self.manager = self.create_employee(
            user=self.manager_user,
            department=self.technology,
            number="MCR-M001",
            first_name="Jefe",
        )

        self.colleague = self.create_employee(
            user=self.colleague_user,
            department=self.technology,
            number="MCR-T001",
            first_name="Colega",
        )

        self.finance_employee = self.create_employee(
            user=self.finance_user,
            department=self.finance,
            number="MCR-F001",
            first_name="Finanzas",
        )

        manager_group, _ = Group.objects.get_or_create(name="Jefe de departamento")
        self.manager_user.groups.add(manager_group)

        DepartmentSupervisor.objects.create(
            employee=self.manager,
            department=self.technology,
            assigned_by=self.manager_user,
        )

    def create_employee(
        self,
        *,
        user,
        department,
        number,
        first_name,
    ):
        """Crea un empleado para las pruebas."""

        return Employee.objects.create(
            user=user,
            department=department,
            employee_number=number,
            first_name=first_name,
            last_name="Prueba",
            category="ADMINISTRATIVE",
            hired_at=date(2026, 11, 23),
        )

    def test_manager_sees_department_colleague(self):
        """Un jefe puede consultar a su equipo."""

        accessible = get_accessible_employees(self.manager_user)

        self.assertIn(self.colleague, accessible)

    def test_manager_cannot_see_other_departments(self):
        """Un jefe no puede consultar otros departamentos."""

        accessible = get_accessible_employees(self.manager_user)

        self.assertNotIn(self.finance_employee, accessible)

    def test_employee_sees_only_themselves(self):
        """Un empleado consulta únicamente su registro."""

        accessible = get_accessible_employees(self.finance_user)

        self.assertEqual(
            set(accessible),
            {self.finance_employee},
        )

    def test_superuser_sees_everyone(self):
        """El superadministrador consulta todos los empleados."""

        self.manager_user.is_superuser = True
        self.manager_user.save(update_fields=["is_superuser"])

        accessible = get_accessible_employees(self.manager_user)

        self.assertEqual(accessible.count(), 3)

    def test_inactive_user_cannot_access_employees(self):
        """Una cuenta desactivada no puede consultar empleados."""

        self.manager_user.is_active = False
        self.manager_user.save(update_fields=["is_active"])

        accessible = get_accessible_employees(self.manager_user)

        self.assertFalse(accessible.exists())

    def test_manager_without_supervision_sees_only_self(self):
        """Sin supervisión, el jefe únicamente se consulta a sí mismo."""

        DepartmentSupervisor.objects.filter(employee=self.manager).delete()

        accessible = get_accessible_employees(self.manager_user)

        self.assertEqual(set(accessible), {self.manager})

    def test_revoked_supervision_removes_access(self):
        """Revocar supervisión elimina acceso al equipo."""

        before = get_accessible_employees(self.manager_user)

        self.assertIn(self.colleague, before)

        DepartmentSupervisor.objects.filter(employee=self.manager).delete()

        after = get_accessible_employees(self.manager_user)

        self.assertNotIn(self.colleague, after)

    def test_anonymous_user_cannot_access_employees(self):
        """Un usuario anónimo no puede consultar empleados."""

        accessible = get_accessible_employees(AnonymousUser())

        self.assertFalse(accessible.exists())

    def test_manager_without_group_cannot_access_team(self):
        """Una asignación de supervisión no concede acceso por sí sola."""

        self.manager_user.groups.clear()

        accessible = get_accessible_employees(self.manager_user)

        self.assertNotIn(self.colleague, accessible)
        self.assertIn(self.manager, accessible)
