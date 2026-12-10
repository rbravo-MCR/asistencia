from dataclasses import dataclass
from uuid import UUID

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.attendance_credentials.services.assign_pin import assign_pin
from apps.departments.models import Department
from apps.employees.models import Employee, EmploymentCategory
from apps.employees.services.commands import OnboardEmployeeCommand
from apps.identity.passwords import PROVISIONAL_PASSWORD


@dataclass(frozen=True, slots=True)
class OnboardEmployeeResult:
    employee_id: UUID
    user_id: UUID
    pin: str | None


@transaction.atomic
def onboard_employee(
    command: OnboardEmployeeCommand,
) -> OnboardEmployeeResult:
    user_model = get_user_model()

    email = user_model.objects.normalize_identifier(command.email)

    if command.password == "":
        raise ValidationError("La contraseña es obligatoria.")

    if command.category not in EmploymentCategory.values:
        raise ValidationError("La categoría laboral no es válida.")

    if not command.requires_attendance and not command.attendance_exemption_reason.strip():
        raise ValidationError("La exención requiere un motivo.")

    department = Department.objects.get(pk=command.department_id)

    provisional = command.password is None
    if not provisional:
        validate_password(command.password, user=user_model(email=email))

    user = user_model.objects.create_user(
        email=email,
        password=PROVISIONAL_PASSWORD if provisional else command.password,
        must_change_password=provisional,
    )

    employee = Employee.objects.create(
        user=user,
        department=department,
        employee_number=command.employee_number,
        first_name=command.first_name,
        last_name=command.last_name,
        category=command.category,
        hired_at=command.hired_at,
        birth_date=command.birth_date,
        position_id=command.position_id,
        manager_id=command.manager_id,
        address=command.address,
        rfc=command.rfc,
        mobile=command.mobile,
        nss=command.nss,
        clabe=command.clabe,
        bank=command.bank,
        requires_attendance=command.requires_attendance,
        attendance_exemption_reason=(command.attendance_exemption_reason.strip()),
    )

    pin = None

    if employee.requires_attendance:
        pin = assign_pin(employee)

    return OnboardEmployeeResult(
        employee_id=employee.id,
        user_id=user.id,
        pin=pin,
    )
