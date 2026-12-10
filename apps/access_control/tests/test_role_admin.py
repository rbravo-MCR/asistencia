from django.contrib.auth.models import Group, Permission
from django.test import TestCase
from django.urls import reverse

from apps.identity.models import User


class RoleAdminPortalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin-roles@example.invalid", "StrongPass-2026!")
        cls.regular = User.objects.create_user("user-roles@example.invalid", "StrongPass-2026!")

    def test_only_superuser_can_manage_roles(self):
        self.client.force_login(self.regular)
        self.assertEqual(self.client.get(reverse("access_control:roles")).status_code, 403)
        self.assertEqual(self.client.post(reverse("access_control:sync_roles")).status_code, 403)

    def test_superuser_can_sync_create_edit_and_assign_roles(self):
        self.client.force_login(self.admin)

        # 1. Sincronizar roles base.
        self.assertEqual(
            self.client.post(reverse("access_control:sync_roles")).status_code,
            302,
        )
        self.assertTrue(Group.objects.filter(name="Director").exists())

        # 2. Crear rol personalizado con permiso específico.
        perm = Permission.objects.get(
            content_type__app_label="planning", codename="assign_shifts"
        )
        create_resp = self.client.post(
            reverse("access_control:roles"),
            {"name": "Coordinador de turnos", "permissions": [perm.pk]},
        )
        self.assertEqual(create_resp.status_code, 302)
        custom_role = Group.objects.get(name="Coordinador de turnos")
        self.assertIn(perm, custom_role.permissions.all())

        # 3. Editar permisos del rol.
        view_emp = Permission.objects.get(
            content_type__app_label="employees", codename="view_employee"
        )
        edit_resp = self.client.post(
            reverse("access_control:role_edit", args=[custom_role.pk]),
            {"permissions": [perm.pk, view_emp.pk]},
        )
        self.assertEqual(edit_resp.status_code, 302)
        self.assertEqual(set(custom_role.permissions.all()), {perm, view_emp})

        # 4. Asignar roles a un usuario.
        director_group = Group.objects.get(name="Director")
        assign_resp = self.client.post(
            reverse("access_control:assign_user_roles"),
            {"user": str(self.regular.pk), "groups": [custom_role.pk, director_group.pk]},
        )
        self.assertEqual(assign_resp.status_code, 302)
        self.assertEqual(set(self.regular.groups.all()), {custom_role, director_group})
