from datetime import date
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import TestCase

from apps.attendance_credentials.models import AttendanceCredential
from apps.departments.models import Department
from apps.employees.models import Employee
from apps.employees.services.commands import OnboardEmployeeCommand
from apps.employees.services.onboard_employee import onboard_employee


class OnboardEmployeeTests(TestCase):
    def setUp(self):
        self.department = Department.objects.create(name="Tecnología")

        self.command = OnboardEmployeeCommand(
            email="empleado@example.com",
            password="Temporal-Segura-2026!x",
            employee_number="MCR-001",
            first_name="Empleado",
            last_name="Prueba",
            department_id=self.department.id,
            category="ADMINISTRATIVE",
            hired_at=date(2026, 11, 23),
        )

    def test_creates_user_employee_and_pin(self):
        """El alta crea usuario, empleado y credencial."""

        result = onboard_employee(self.command)

        self.assertEqual(
            get_user_model().objects.count(),
            1,
        )

        self.assertEqual(
            Employee.objects.count(),
            1,
        )

        self.assertEqual(
            AttendanceCredential.objects.count(),
            1,
        )

        employee = Employee.objects.get(pk=result.employee_id)

        self.assertEqual(
            employee.user_id,
            result.user_id,
        )

        self.assertTrue(employee.requires_attendance)

        self.assertIsNotNone(result.pin)
        self.assertEqual(len(result.pin), 4)

    def test_duplicate_employee_number_is_rejected(self):
        """No permite números de empleado duplicados."""

        onboard_employee(self.command)

        duplicate = OnboardEmployeeCommand(
            email="otro@example.com",
            password="Temporal-Segura-2026!y",
            employee_number="MCR-001",
            first_name="Otro",
            last_name="Empleado",
            department_id=self.department.id,
            category="ADMINISTRATIVE",
            hired_at=date(2026, 11, 23),
        )

        with self.assertRaises(IntegrityError):
            onboard_employee(duplicate)

        self.assertEqual(
            Employee.objects.count(),
            1,
        )

        self.assertEqual(
            get_user_model().objects.count(),
            1,
        )

    def test_duplicate_email_is_rejected(self):
        """No permite cuentas duplicadas."""

        onboard_employee(self.command)

        duplicate = OnboardEmployeeCommand(
            email="empleado@example.com",
            password="Temporal-Segura-2026!y",
            employee_number="MCR-002",
            first_name="Otro",
            last_name="Empleado",
            department_id=self.department.id,
            category="ADMINISTRATIVE",
            hired_at=date(2026, 11, 23),
        )

        with self.assertRaises(IntegrityError):
            onboard_employee(duplicate)

        self.assertEqual(
            get_user_model().objects.count(),
            1,
        )

        self.assertEqual(
            Employee.objects.count(),
            1,
        )

    def test_rollback_when_pin_assignment_fails(self):
        """Si falla el PIN, se revierte todo el alta."""

        with patch(
            "apps.employees.services.onboard_employee.assign_pin",
            side_effect=RuntimeError("Error simulado"),
        ):
            with self.assertRaises(RuntimeError):
                onboard_employee(self.command)

        self.assertEqual(
            get_user_model().objects.count(),
            0,
        )

        self.assertEqual(
            Employee.objects.count(),
            0,
        )

        self.assertEqual(
            AttendanceCredential.objects.count(),
            0,
        )

    def test_invalid_department_does_not_create_user(self):
        """No crea usuarios si el departamento no existe."""

        invalid_command = OnboardEmployeeCommand(
            email="empleado@example.com",
            password="Temporal-Segura-2026!x",
            employee_number="MCR-001",
            first_name="Empleado",
            last_name="Prueba",
            department_id=uuid4(),
            category="ADMINISTRATIVE",
            hired_at=date(2026, 11, 23),
        )

        with self.assertRaises(Department.DoesNotExist):
            onboard_employee(invalid_command)

        self.assertEqual(
            get_user_model().objects.count(),
            0,
        )

    def test_employee_has_attendance_enabled(self):
        """Las altas normales siempre requieren asistencia."""

        result = onboard_employee(self.command)

        employee = Employee.objects.get(pk=result.employee_id)

        self.assertTrue(employee.requires_attendance)

        self.assertEqual(
            employee.attendance_exemption_reason,
            "",
        )
