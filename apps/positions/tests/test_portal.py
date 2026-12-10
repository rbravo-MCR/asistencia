from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from apps.positions.models import Position

class PositionPortalTests(TestCase):
    def test_anonymous_redirects_to_login(self):
        response = self.client.get(reverse('positions:list'))
        self.assertEqual(response.status_code, 302)

    def test_seeded_model_can_be_created(self):
        item = Position.objects.create(name='Analista')
        self.assertTrue(item.is_active)

    def test_toggle_get_not_allowed_for_authorized_user(self):
        user_model = get_user_model()
        attrs = {user_model.USERNAME_FIELD: 'pos-admin@example.com', 'password': 'test-pass-321'}
        user = user_model.objects.create_superuser(**attrs)
        self.client.force_login(user)
        item = Position.objects.create(name='Analista')
        response = self.client.get(reverse('positions:toggle', args=[item.pk]))
        self.assertEqual(response.status_code, 405)
        item.refresh_from_db()
        self.assertTrue(item.is_active)

    def test_toggle_by_superuser(self):
        user_model = get_user_model()
        user = user_model.objects.create_superuser(**{user_model.USERNAME_FIELD:'pos-admin@example.com','password':'test-pass-321'})
        self.client.force_login(user)
        item = Position.objects.create(name='Analista')
        response = self.client.post(reverse('positions:toggle', args=[item.pk]))
        self.assertRedirects(response, reverse('positions:list'))
        item.refresh_from_db()
        self.assertFalse(item.is_active)
