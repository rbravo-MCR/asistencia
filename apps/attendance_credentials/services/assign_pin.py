from django.db import IntegrityError, transaction
from psycopg import errors

from apps.attendance_credentials.models import AttendanceCredential
from apps.attendance_credentials.services.generate_pin import generate_pin
from apps.attendance_credentials.services.hash_pin import hash_pin
from apps.attendance_credentials.services.pin_lookup import build_pin_lookup

MAX_PIN_ATTEMPTS = 100

PIN_LOOKUP_CONSTRAINT = "attendance_credentials_pin_lookup_key"


class PinExhaustedError(Exception):
    """No existen candidatos disponibles tras los intentos permitidos."""


class PinAlreadyAssignedError(Exception):
    """El empleado ya tiene una credencial asignada."""


def is_pin_collision(exc: IntegrityError) -> bool:
    """Determina si PostgreSQL rechazó un índice PIN duplicado."""

    cause = exc.__cause__

    if not isinstance(cause, errors.UniqueViolation):
        return False

    constraint_name = cause.diag.constraint_name

    return constraint_name == PIN_LOOKUP_CONSTRAINT


def assign_pin(employee) -> str:
    """Asigna un PIN único y devuelve su valor para entrega inicial."""

    if AttendanceCredential.objects.filter(employee=employee).exists():
        raise PinAlreadyAssignedError("El empleado ya tiene una credencial.")

    for _ in range(MAX_PIN_ATTEMPTS):
        pin = generate_pin()

        try:
            with transaction.atomic():
                AttendanceCredential.objects.create(
                    employee=employee,
                    pin_hash=hash_pin(pin),
                    pin_lookup=build_pin_lookup(pin),
                )

            return pin

        except IntegrityError as exc:
            if not is_pin_collision(exc):
                raise

    raise PinExhaustedError("No fue posible asignar un PIN disponible.")
