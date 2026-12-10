from dataclasses import dataclass
from datetime import date, timedelta

from django.contrib.auth.models import Group
from django.db import transaction

from apps.access_control.policies.approvals import ROLE_DIRECTOR, ROLE_HR, ROLE_MANAGER
from apps.attendance.models import WorkCenter
from apps.attendance_credentials.models import AttendanceCredential
from apps.departments.models import DepartmentSupervisor
from apps.employees.models import Employee
from apps.leaves.models import Holiday, VacationBalance
from apps.planning.domain.modality import WorkModality, allowed_modalities


def _nth_monday(year: int, month: int, nth: int) -> date:
    first = date(year, month, 1)
    offset = (0 - first.weekday()) % 7
    return first + timedelta(days=offset + (nth - 1) * 7)


def mexican_official_holidays(year: int) -> list[tuple[date, str]]:
    """Días de descanso obligatorio en México (LFT Art. 74)."""
    holidays = [
        (date(year, 1, 1), "Año Nuevo"),
        (_nth_monday(year, 2, 1), "Día de la Constitución"),
        (_nth_monday(year, 3, 3), "Natalicio de Benito Juárez"),
        (date(year, 5, 1), "Día del Trabajo"),
        (date(year, 9, 16), "Día de la Independencia"),
        (_nth_monday(year, 11, 3), "Día de la Revolución Mexicana"),
        (date(year, 12, 25), "Navidad"),
    ]
    if year >= 2024 and (year - 2024) % 6 == 0:
        holidays.append((date(year, 10, 1), "Transmisión del Poder Ejecutivo Federal"))
    return sorted(holidays, key=lambda item: item[0])


@transaction.atomic
def seed_mexican_holidays(year: int) -> tuple[int, int]:
    """Crea de forma idempotente los festivos oficiales de México para un año."""
    created_count = 0
    existing_count = 0
    for holiday_date, name in mexican_official_holidays(year):
        _, created = Holiday.objects.get_or_create(
            date=holiday_date,
            defaults={"name": name, "is_active": True},
        )
        if created:
            created_count += 1
        else:
            existing_count += 1
    return created_count, existing_count


@dataclass(frozen=True)
class ReadinessFinding:
    code: str
    blocking: bool
    message: str


@dataclass(frozen=True)
class ReadinessReport:
    active_employees: int
    active_centers: int
    active_holidays: int
    findings: tuple[ReadinessFinding, ...]

    @property
    def has_blocking_issues(self) -> bool:
        return any(item.blocking for item in self.findings)


def audit_hr_readiness(*, reference_year: int) -> ReadinessReport:
    """Audita prerrequisitos de datos reales antes del piloto o salida a producción."""
    findings: list[ReadinessFinding] = []
    employees = list(
        Employee.objects.filter(is_active=True).select_related("department", "user")
    )
    active_centers = list(WorkCenter.objects.filter(is_active=True).prefetch_related("employees"))
    active_holidays = Holiday.objects.filter(is_active=True, date__year=reference_year).count()

    if not employees:
        findings.append(
            ReadinessFinding(
                code="NO_ACTIVE_EMPLOYEES",
                blocking=True,
                message="No hay empleados activos registrados en la base de datos.",
            )
        )

    if not active_centers:
        findings.append(
            ReadinessFinding(
                code="NO_ACTIVE_CENTERS",
                blocking=True,
                message="No hay centros de trabajo activos configurados con coordenadas reales.",
            )
        )

    for role_name in (ROLE_HR, ROLE_DIRECTOR):
        group = Group.objects.filter(name=role_name).first()
        if group is None or not group.user_set.filter(is_active=True).exists():
            findings.append(
                ReadinessFinding(
                    code=f"MISSING_ROLE_{role_name.upper().replace(' ', '_')}",
                    blocking=True,
                    message=f"No hay ningún usuario activo asignado al rol «{role_name}».",
                )
            )

    if active_holidays == 0:
        findings.append(
            ReadinessFinding(
                code="NO_HOLIDAYS",
                blocking=False,
                message=f"No hay días festivos activos configurados para {reference_year}.",
            )
        )

    if employees:
        emp_ids = {emp.pk for emp in employees}
        with_pin = set(
            AttendanceCredential.objects.filter(
                employee_id__in=emp_ids, is_active=True
            ).values_list("employee_id", flat=True)
        )
        missing_pin = [
            emp.employee_number
            for emp in employees
            if emp.requires_attendance and emp.pk not in with_pin
        ]
        if missing_pin:
            findings.append(
                ReadinessFinding(
                    code="MISSING_ATTENDANCE_PIN",
                    blocking=True,
                    message=f"Empleados sin credencial PIN activa: {', '.join(missing_pin[:10])}.",
                )
            )

        supervised_depts = set(
            DepartmentSupervisor.objects.filter(
                employee__is_active=True,
                employee__user__is_active=True,
                employee__user__groups__name=ROLE_MANAGER,
            ).values_list("department_id", flat=True)
        )
        without_reviewer = [
            emp.employee_number
            for emp in employees
            if emp.manager_id is None and emp.department_id not in supervised_depts
        ]
        if without_reviewer:
            findings.append(
                ReadinessFinding(
                    code="MISSING_REVIEWER",
                    blocking=True,
                    message=(
                        "Empleados sin jefe inmediato ni supervisor departamental activo: "
                        f"{', '.join(without_reviewer[:10])}."
                    ),
                )
            )

        authorized_onsite = {
            emp.pk for center in active_centers for emp in center.employees.all()
        }
        missing_center_auth = [
            emp.employee_number
            for emp in employees
            if emp.requires_attendance
            and WorkModality.HOME_OFFICE not in allowed_modalities(emp.department.name)
            and emp.pk not in authorized_onsite
        ]
        if missing_center_auth:
            findings.append(
                ReadinessFinding(
                    code="MISSING_CENTER_AUTHORIZATION",
                    blocking=True,
                    message=(
                        "Empleados presenciales sin centro de trabajo autorizado: "
                        f"{', '.join(missing_center_auth[:10])}."
                    ),
                )
            )

        with_balance = set(
            VacationBalance.objects.filter(employee_id__in=emp_ids).values_list(
                "employee_id", flat=True
            )
        )
        missing_balance = [emp.employee_number for emp in employees if emp.pk not in with_balance]
        if missing_balance:
            findings.append(
                ReadinessFinding(
                    code="MISSING_VACATION_BALANCE",
                    blocking=False,
                    message=(
                        "Empleados sin saldo inicial de vacaciones cargado por RH: "
                        f"{', '.join(missing_balance[:10])}."
                    ),
                )
            )

    return ReadinessReport(
        active_employees=len(employees),
        active_centers=len(active_centers),
        active_holidays=active_holidays,
        findings=tuple(findings),
    )
