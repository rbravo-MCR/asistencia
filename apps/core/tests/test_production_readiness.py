from datetime import date
from unittest.mock import patch

from django.core.management import call_command
from django.db import DatabaseError
from django.test import TestCase

from apps.core.services import audit_hr_readiness, mexican_official_holidays
from apps.leaves.models import Holiday


class ProductionReadinessTests(TestCase):
    def test_health_live_and_ready_endpoints(self):
        live = self.client.get("/api/v1/health/live")
        self.assertEqual(live.status_code, 200)
        self.assertEqual(live.json(), {"status": "ok"})

        ready = self.client.get("/api/v1/health/ready")
        self.assertEqual(ready.status_code, 200)
        self.assertEqual(ready.json(), {"status": "ok", "database": "ok"})

        with patch("config.api.connection.cursor", side_effect=DatabaseError("down")):
            degraded = self.client.get("/api/v1/health/ready")
        self.assertEqual(degraded.status_code, 503)
        self.assertEqual(degraded.json(), {"status": "degraded", "database": "unavailable"})

    def test_seed_mx_holidays_is_idempotent_and_includes_sexenio_date(self):
        self.assertEqual(len(mexican_official_holidays(2026)), 7)
        self.assertIn(
            (date(2030, 10, 1), "Transmisión del Poder Ejecutivo Federal"),
            mexican_official_holidays(2030),
        )
        call_command("seed_mx_holidays", year=[2026], verbosity=0)
        call_command("seed_mx_holidays", year=[2026], verbosity=0)
        self.assertEqual(Holiday.objects.filter(date__year=2026).count(), 7)

    def test_audit_hr_readiness_detects_missing_setup_on_empty_db(self):
        report = audit_hr_readiness(reference_year=2026)
        self.assertTrue(report.has_blocking_issues)
        codes = {item.code for item in report.findings}
        self.assertIn("NO_ACTIVE_EMPLOYEES", codes)
        self.assertIn("NO_ACTIVE_CENTERS", codes)
