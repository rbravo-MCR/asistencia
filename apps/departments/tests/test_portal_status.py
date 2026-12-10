from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.departments.models import Department


class DepartmentStatusTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_superuser(
            email="departamentos@example.invalid", password="solo-para-prueba"
        )
        cls.department = Department.objects.create(name="Operaciones")

    def setUp(self):
        self.client.force_login(self.user)

    def test_status_change_updates_list_filters_and_detail(self):
        url = reverse("departments:list")
        self.assertContains(self.client.get(url, {"status": "active"}), "Operaciones")
        edit = reverse("departments:edit", args=[self.department.pk])
        self.client.post(edit, {"name": "Operaciones", "is_active": "false"})
        self.assertNotContains(self.client.get(url, {"status": "active"}), "Operaciones")
        self.assertContains(self.client.get(url, {"status": "inactive"}), "Operaciones")
        detail = reverse("departments:detail", args=[self.department.pk])
        self.assertContains(self.client.get(detail), "Departamento inactivo")

    def test_unclassified_department_keeps_its_status_when_only_renamed(self):
        self.department.is_active = None
        self.department.save()
        edit = reverse("departments:edit", args=[self.department.pk])
        self.client.post(edit, {"name": "Operaciones locales"})
        self.department.refresh_from_db()
        self.assertIsNone(self.department.is_active)
        url = reverse("departments:list")
        self.assertContains(self.client.get(url, {"status": "unknown"}), "Operaciones locales")
        self.assertNotContains(self.client.get(url, {"status": "inactive"}), "Operaciones locales")

    def test_department_pages_share_one_main_landmark(self):
        for name in ("edit", "detail", "assign_supervisor"):
            with self.subTest(name=name):
                url = reverse(f"departments:{name}", args=[self.department.pk])
                self.assertContains(self.client.get(url), "<main ", count=1)
