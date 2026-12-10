import os
from datetime import date, time, timedelta

import pytest
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.utils import timezone
from playwright.sync_api import sync_playwright

from apps.attendance_credentials.services.assign_pin import assign_pin
from apps.departments.models import Department
from apps.employees.models import Employee
from apps.identity.models import User
from apps.leaves.services import adjust_vacation_balance
from apps.planning.models import ShiftAssignment, ShiftSlot


def _next_monday(reference: date) -> date:
    days_ahead = (7 - reference.weekday()) % 7 or 7
    return reference + timedelta(days=days_ahead)


def _login(page, base_url: str, email: str, password: str) -> None:
    page.goto(f"{base_url}/login/", wait_until="networkidle")
    page.fill('input[name="username"]', email)
    page.fill('input[name="password"]', password)
    page.click('button[type="submit"]')
    page.wait_for_load_state("networkidle")


def _logout(page) -> None:
    page.locator("form button.logout-btn").click()
    page.wait_for_load_state("networkidle")


@pytest.mark.django_db(transaction=True)
def test_browser_flows_employee_manager_director_and_hr(live_server):
    """Confirma en Chromium los flujos completos de Empleado, Jefe, Director y RH."""
    call_command("seed_roles", verbosity=0)

    password = "BrowserFlow-2026!"
    dept = Department.objects.create(name="Reservas")

    def create_actor(key: str, *, manager=None, role: str | None = None):
        user = User.objects.create_user(f"{key}@browser.invalid", password)
        if role:
            user.groups.add(Group.objects.get(name=role))
        emp = Employee.objects.create(
            user=user,
            department=dept,
            employee_number=f"BRW-{key.upper()}",
            first_name=key.capitalize(),
            last_name="Navegador",
            category="OPERATIONAL",
            hired_at=date(2025, 1, 1),
            manager=manager,
        )
        return emp

    boss = create_actor("jefe", role="Jefe de departamento")
    director = create_actor("director", role="Director")
    hr = create_actor("rh", role="Recursos Humanos")
    employee = create_actor("ana", manager=boss)
    pin = assign_pin(employee)

    # Turno Home Office hoy para marcar entrada desde el navegador.
    today = timezone.localdate()
    slot = ShiftSlot.objects.create(
        label="Home Office Diario", date=today, start=time(0, 1), end=time(23, 59)
    )
    ShiftAssignment.objects.create(
        employee=employee, date=today, slot=slot, modality="HOME_OFFICE"
    )
    adjust_vacation_balance(employee, delta_days=12, actor=hr.user, note="Saldo inicial navegador")

    # Dos días hábiles futuros (lunes y martes de la próxima semana).
    vac_start = _next_monday(today)
    vac_end = vac_start + timedelta(days=1)

    base_url = live_server.url
    page_errors: list[str] = []
    server_errors: list[str] = []

    previous_async_unsafe = os.environ.get("DJANGO_ALLOW_ASYNC_UNSAFE")
    os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1280, "height": 900})
            page = context.new_page()
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.on(
                "response",
                lambda res: server_errors.append(f"{res.status} {res.url}")
                if res.status >= 500
                else None,
            )

            # 1. EMPLEADO: Login -> Dashboard -> Marcaje Home Office -> Solicitud de vacaciones.
            _login(page, base_url, employee.user.email, password)
            assert "Hola, Ana Navegador" in page.content()

            page.locator('a.nav-item[title="Asistencia"]').click()
            page.wait_for_load_state("networkidle")
            page.locator('input[name="pin"]').fill(pin)
            page.locator('button:has-text("Registrar entrada")').click()
            page.wait_for_load_state("networkidle")
            assert "Entrada" in page.content()

            page.locator('a.nav-item[title="Vacaciones"]').click()
            page.wait_for_load_state("networkidle")
            assert "12" in page.locator(".leaves-metrics").inner_text()
            page.fill('input[name="start_date"]', vac_start.isoformat())
            page.fill('input[name="end_date"]', vac_end.isoformat())
            page.fill('textarea[name="reason"]', "Vacaciones de prueba en navegador")
            page.click('button:has-text("Enviar solicitud")')
            page.wait_for_load_state("networkidle")
            assert "Pendiente de jefe" in page.content()
            assert "10" in page.locator(".leaves-metrics").inner_text()
            _logout(page)

            # 2. JEFE: Login -> Dashboard -> Aprobaciones -> Autorizar.
            _login(page, base_url, boss.user.email, password)
            assert "Por autorizar (Jefatura)" in page.content()
            page.locator('a.nav-item[title="Aprobaciones"]').click()
            page.wait_for_load_state("networkidle")
            page.locator('a:has-text("Ver solicitud")').first.click()
            page.wait_for_load_state("networkidle")
            page.select_option('select[name="decision"]', "APPROVE")
            page.fill('textarea[name="note"]', "Autorizado en navegador")
            page.click('button:has-text("Guardar decisión")')
            page.wait_for_load_state("networkidle")
            assert "Pendiente de dirección" in page.content()
            _logout(page)

            # 3. DIRECTOR: Login -> Aprobaciones (Dirección) -> Dar visto bueno.
            _login(page, base_url, director.user.email, password)
            assert "Visto bueno (Dirección)" in page.content()
            page.locator('a.nav-item[title="Aprobaciones"]').click()
            page.wait_for_load_state("networkidle")
            page.locator('a:has-text("Ver solicitud")').first.click()
            page.wait_for_load_state("networkidle")
            page.select_option('select[name="decision"]', "APPROVE")
            page.fill('textarea[name="note"]', "Visto bueno en navegador")
            page.click('button:has-text("Guardar decisión")')
            page.wait_for_load_state("networkidle")
            assert "Aprobada" in page.content()
            _logout(page)

            # 4. RH: Login -> Aprobaciones (RH) -> Marcar enterado -> Reportes.
            _login(page, base_url, hr.user.email, password)
            assert "Notificaciones pendientes para RH" in page.content()
            page.locator('a.nav-item[title="Aprobaciones"]').click()
            page.wait_for_load_state("networkidle")
            page.locator('button:has-text("Marcar enterado")').first.click()
            page.wait_for_load_state("networkidle")
            assert "Notificación marcada como enterada." in page.content()

            page.locator('a.nav-item[title="Reportes"]').click()
            page.wait_for_load_state("networkidle")
            page.fill('input[name="start"]', today.isoformat())
            page.fill('input[name="end"]', vac_end.isoformat())
            page.click('button:has-text("Generar reporte")')
            page.wait_for_load_state("networkidle")
            report_text = page.locator("main").inner_text()
            assert "Total general" in report_text
            assert "Ana Navegador" in report_text
            _logout(page)

            # 5. EMPLEADO: Cancela vacaciones aprobadas antes de inicio -> verifica reembolso a 12 días.
            _login(page, base_url, employee.user.email, password)
            page.locator('a.nav-item[title="Vacaciones"]').click()
            page.wait_for_load_state("networkidle")
            page.locator('a:has-text("Ver solicitud")').first.click()
            page.wait_for_load_state("networkidle")
            page.fill('textarea[name="reason"]', "Cancelación verificada en navegador")
            page.click('button:has-text("Cancelar solicitud")')
            page.wait_for_load_state("networkidle")
            assert "Cancelada" in page.content()
            assert "Disponibles: 12 · En trámite: 0 · Utilizados: 0" in page.content()

            browser.close()
    finally:
        if previous_async_unsafe is None:
            os.environ.pop("DJANGO_ALLOW_ASYNC_UNSAFE", None)
        else:
            os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = previous_async_unsafe

    assert page_errors == [], f"Errores JS en navegador: {page_errors}"
    assert server_errors == [], f"Errores HTTP 5xx: {server_errors}"
