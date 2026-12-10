from django.test import TestCase
from django.urls import reverse
from uuid import uuid4

class DepartmentPortalAuthTests(TestCase):
    def test_anonymous_list_redirects_to_login(self):
        response = self.client.get(reverse("departments:list"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response.url)

    def test_anonymous_create_redirects_to_login(self):
        response = self.client.get(reverse("departments:create"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response.url)

    def test_anonymous_supervisor_assignment_redirects_to_login(self):
        response = self.client.get(
            reverse("departments:assign_supervisor", kwargs={"pk": str(uuid4())},
          )
        )
        self.assertEqual(response.status_code, 302)
        
