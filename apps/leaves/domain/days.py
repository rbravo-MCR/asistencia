from collections.abc import Collection
from datetime import date, timedelta

from .workflow import InvalidDateRangeError, LeaveKind, policy_for_kind


def count_requested_days(
    kind: str | LeaveKind,
    start_date: date,
    end_date: date,
    *,
    holidays: Collection[date] = (),
    scheduled_dates: Collection[date] = (),
) -> int:
    """Calcula los días solicitados según el tipo de solicitud.

    - Vacaciones: cuenta días hábiles (lunes a viernes) excluyendo festivos,
      más cualquier fin de semana con turno asignado explícitamente (salvo festivo).
    - Permisos: cuenta días calendario en el rango solicitado.
    """
    leave_kind = LeaveKind(kind)
    policy = policy_for_kind(leave_kind)
    if end_date < start_date:
        raise InvalidDateRangeError("La fecha de término debe ser igual o posterior a la de inicio.")

    calendar_days = (end_date - start_date).days + 1
    if calendar_days > policy.max_calendar_span:
        raise InvalidDateRangeError(
            f"El rango no puede superar {policy.max_calendar_span} días calendario."
        )

    if leave_kind == LeaveKind.PERMIT:
        return calendar_days

    holiday_set = frozenset(holidays)
    scheduled_set = frozenset(scheduled_dates)
    days = 0
    cursor = start_date
    while cursor <= end_date:
        is_workday = cursor.weekday() < 5 or cursor in scheduled_set
        if is_workday and cursor not in holiday_set:
            days += 1
        cursor += timedelta(days=1)

    if days < 1:
        raise InvalidDateRangeError(
            "El rango seleccionado no incluye días laborables para descontar vacaciones."
        )
    return days
