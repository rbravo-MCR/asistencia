from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase

from apps.access_control.management.commands.seed_roles import (
    ROLE_PERMISSIONS,
)


class RoleTests(TestCase):
    def test_roles_are_created(self):
        """El comando crea los roles definidos."""

        call_command("seed_roles", verbosity=0)

        for role_name in ROLE_PERMISSIONS:
            self.assertTrue(Group.objects.filter(name=role_name).exists())

    def test_seed_is_idempotent(self):
        """Ejecutarlo varias veces no duplica grupos."""

        call_command("seed_roles", verbosity=0)
        call_command("seed_roles", verbosity=0)

        self.assertEqual(
            Group.objects.filter(name__in=ROLE_PERMISSIONS.keys()).count(),
            len(ROLE_PERMISSIONS),
        )

    def test_hr_permissions(self):
        """Recursos Humanos recibe los permisos esperados."""

        call_command("seed_roles", verbosity=0)

        group = Group.objects.get(name="Recursos Humanos")

        actual = set(
            group.permissions.values_list(
                "content_type__app_label",
                "codename",
            )
        )

        expected = set(ROLE_PERMISSIONS["Recursos Humanos"])

        self.assertEqual(actual, expected)

    def test_managers_have_no_global_employee_permissions(self):
        """Un jefe no recibe acceso global a empleados."""

        call_command("seed_roles", verbosity=0)

        group = Group.objects.get(name="Jefe de departamento")

        self.assertFalse(group.permissions.exists())
