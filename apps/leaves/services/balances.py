import logging

from django.db import transaction

from apps.employees.models import Employee
from apps.leaves.domain.workflow import (
    BalanceEffect,
    InsufficientBalanceError,
    LeaveDomainError,
)
from apps.leaves.models import BalanceMovement, VacationBalance

logger = logging.getLogger(__name__)

_EFFECT_DELTAS: dict[BalanceEffect, tuple[str, int, int, int]] = {
    BalanceEffect.RESERVE: (BalanceMovement.Kind.RESERVE, -1, +1, 0),
    BalanceEffect.RELEASE: (BalanceMovement.Kind.RELEASE, +1, -1, 0),
    BalanceEffect.CONSUME: (BalanceMovement.Kind.CONSUME, 0, -1, +1),
    BalanceEffect.REFUND: (BalanceMovement.Kind.REFUND, +1, 0, -1),
}


def get_or_create_balance(employee: Employee, *, lock: bool = False) -> VacationBalance:
    """Obtiene o inicializa el saldo de vacaciones del empleado."""
    balance, _ = VacationBalance.objects.get_or_create(employee=employee)
    if lock:
        balance = VacationBalance.objects.select_for_update().get(pk=balance.pk)
    return balance


def apply_balance_effect(
    employee: Employee,
    *,
    effect: BalanceEffect,
    days: int,
    actor,
    leave_request=None,
    note: str = "",
) -> BalanceMovement | None:
    """Aplica una transición de saldo y registra su movimiento inmutable.

    Debe ejecutarse dentro de una transacción atómica con el empleado bloqueado.
    """
    if effect == BalanceEffect.NONE:
        return None
    if days < 1:
        raise LeaveDomainError("La cantidad de días del movimiento debe ser positiva.")

    movement_kind, sign_avail, sign_res, sign_used = _EFFECT_DELTAS[effect]
    delta_available = sign_avail * days
    delta_reserved = sign_res * days
    delta_used = sign_used * days

    balance = get_or_create_balance(employee, lock=True)
    next_available = balance.available_days + delta_available
    next_reserved = balance.reserved_days + delta_reserved
    next_used = balance.used_days + delta_used

    if next_available < 0:
        raise InsufficientBalanceError(
            f"Saldo insuficiente: tienes {balance.available_days} días disponibles "
            f"y solicitaste {days}."
        )
    if next_reserved < 0 or next_used < 0:
        raise LeaveDomainError("Inconsistencia detectada al actualizar el saldo de vacaciones.")

    balance.available_days = next_available
    balance.reserved_days = next_reserved
    balance.used_days = next_used
    balance.save(update_fields=("available_days", "reserved_days", "used_days", "updated_at"))

    movement = BalanceMovement.objects.create(
        balance=balance,
        employee=employee,
        leave_request=leave_request,
        kind=movement_kind,
        delta_available=delta_available,
        delta_reserved=delta_reserved,
        delta_used=delta_used,
        available_after=next_available,
        reserved_after=next_reserved,
        used_after=next_used,
        actor=actor,
        note=note.strip(),
    )
    logger.info(
        "vacation_balance_effect employee=%s request=%s effect=%s days=%s available=%s reserved=%s used=%s",
        employee.pk,
        getattr(leave_request, "pk", None),
        effect,
        days,
        next_available,
        next_reserved,
        next_used,
    )
    return movement


@transaction.atomic
def adjust_vacation_balance(
    employee: Employee,
    *,
    delta_days: int,
    actor,
    kind: str = BalanceMovement.Kind.GRANT,
    note: str = "",
) -> BalanceMovement:
    """Registra una asignación o ajuste manual de días disponibles por RH."""
    if delta_days == 0:
        raise LeaveDomainError("El ajuste de días debe ser distinto de cero.")
    if kind not in (BalanceMovement.Kind.GRANT, BalanceMovement.Kind.ADJUSTMENT):
        raise LeaveDomainError("Tipo de movimiento manual inválido.")
    if kind == BalanceMovement.Kind.GRANT and delta_days < 0:
        raise LeaveDomainError("Una asignación de días debe ser positiva.")
    clean_note = note.strip()
    if not clean_note:
        raise LeaveDomainError("Indica el motivo o respaldo del movimiento de saldo.")

    locked_employee = Employee.objects.select_for_update(of=("self",)).get(pk=employee.pk)
    balance = get_or_create_balance(locked_employee, lock=True)
    next_available = balance.available_days + delta_days
    if next_available < 0:
        raise InsufficientBalanceError(
            f"El ajuste dejaría saldo negativo (disponibles actuales: {balance.available_days})."
        )

    balance.available_days = next_available
    balance.save(update_fields=("available_days", "updated_at"))

    movement = BalanceMovement.objects.create(
        balance=balance,
        employee=locked_employee,
        leave_request=None,
        kind=kind,
        delta_available=delta_days,
        delta_reserved=0,
        delta_used=0,
        available_after=balance.available_days,
        reserved_after=balance.reserved_days,
        used_after=balance.used_days,
        actor=actor,
        note=clean_note,
    )
    logger.info(
        "vacation_balance_adjusted employee=%s kind=%s delta=%s available=%s actor=%s",
        locked_employee.pk,
        kind,
        delta_days,
        balance.available_days,
        actor.pk,
    )
    return movement
