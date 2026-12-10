import logging
from dataclasses import dataclass
from datetime import date, datetime

from django.db import transaction
from django.utils import timezone

from apps.employees.models import Employee
from apps.leaves.domain.days import count_requested_days
from apps.leaves.domain.ports import ApprovalPolicy, Clock, HrNotifier
from apps.leaves.domain.workflow import (
    ACTIVE_LEAVE_STATUSES,
    ApprovalAction,
    ApprovalPermissionError,
    ApprovalStage,
    BalanceEffect,
    CancellationNotAllowedError,
    DecisionChoice,
    InvalidTransitionError,
    LeaveDomainError,
    LeaveKind,
    LeaveStatus,
    OverlappingLeaveError,
    PermitType,
    policy_for_kind,
    resolve_cancellation,
    resolve_decision,
)
from apps.leaves.models import ApprovalEvent, Holiday, LeaveRequest
from apps.leaves.policies.approvals import DjangoApprovalPolicy
from apps.leaves.services.balances import apply_balance_effect
from apps.leaves.services.notifications import DatabaseHrNotifier
from apps.planning.models import ShiftAssignment

logger = logging.getLogger(__name__)


class SystemClock:
    def now(self) -> datetime:
        return timezone.now()

    def today(self) -> date:
        return timezone.localdate()


@dataclass(frozen=True)
class SubmitLeaveCommand:
    kind: str | LeaveKind
    start_date: date
    end_date: date
    reason: str
    permit_type: str = ""


@dataclass(frozen=True)
class DecisionCommand:
    decision: str | DecisionChoice
    note: str = ""


@dataclass(frozen=True)
class CancelCommand:
    reason: str


def _default_policy(policy: ApprovalPolicy | None) -> ApprovalPolicy:
    return DjangoApprovalPolicy() if policy is None else policy


def _default_notifier(notifier: HrNotifier | None) -> HrNotifier:
    return DatabaseHrNotifier() if notifier is None else notifier


def _default_clock(clock: Clock | None) -> Clock:
    return SystemClock() if clock is None else clock


def _normalize_permit_type(kind: LeaveKind, permit_type: str) -> str:
    kind_policy = policy_for_kind(kind)
    clean = (permit_type or "").strip()
    if kind_policy.requires_permit_type:
        if not clean:
            raise LeaveDomainError("Selecciona el tipo de permiso.")
        try:
            return PermitType(clean).value
        except ValueError as exc:
            raise LeaveDomainError("El tipo de permiso seleccionado no es válido.") from exc
    return ""


@transaction.atomic
def submit_leave_request(
    employee: Employee,
    command: SubmitLeaveCommand,
    *,
    actor_user,
) -> LeaveRequest:
    """Registra una solicitud de vacaciones o permiso y reserva saldo si aplica."""
    clean_reason = command.reason.strip()
    if not clean_reason:
        raise LeaveDomainError("Indica el motivo de la solicitud.")

    kind = LeaveKind(command.kind)
    permit_type = _normalize_permit_type(kind, command.permit_type)
    kind_policy = policy_for_kind(kind)

    # Orden de bloqueo consistente: Employee -> VacationBalance -> LeaveRequest.
    locked_employee = Employee.objects.select_for_update(of=("self",)).get(pk=employee.pk)

    holidays = tuple(
        Holiday.objects.filter(
            is_active=True,
            date__range=(command.start_date, command.end_date),
        ).values_list("date", flat=True)
    )
    scheduled_dates = tuple(
        ShiftAssignment.objects.filter(
            employee=locked_employee,
            slot__isnull=False,
            date__range=(command.start_date, command.end_date),
        ).values_list("date", flat=True)
    )
    days = count_requested_days(
        kind,
        command.start_date,
        command.end_date,
        holidays=holidays,
        scheduled_dates=scheduled_dates,
    )

    overlapping = LeaveRequest.objects.filter(
        employee=locked_employee,
        status__in=ACTIVE_LEAVE_STATUSES,
        start_date__lte=command.end_date,
        end_date__gte=command.start_date,
    ).exists()
    if overlapping:
        raise OverlappingLeaveError(
            "Ya existe una solicitud pendiente o aprobada que se traslapa con estas fechas."
        )

    leave_request = LeaveRequest.objects.create(
        employee=locked_employee,
        kind=kind,
        permit_type=permit_type,
        start_date=command.start_date,
        end_date=command.end_date,
        days_requested=days,
        reason=clean_reason,
        status=LeaveStatus.PENDING_MANAGER,
        submitted_by=actor_user,
    )

    if kind_policy.affects_balance:
        apply_balance_effect(
            locked_employee,
            effect=BalanceEffect.RESERVE,
            days=days,
            actor=actor_user,
            leave_request=leave_request,
            note=f"Reserva por solicitud #{leave_request.pk}",
        )

    ApprovalEvent.objects.create(
        leave_request=leave_request,
        stage=ApprovalStage.EMPLOYEE,
        action=ApprovalAction.SUBMITTED,
        from_status="",
        to_status=LeaveStatus.PENDING_MANAGER,
        actor=actor_user,
        note=clean_reason,
    )

    logger.info(
        "leave_request_submitted request=%s employee=%s kind=%s days=%s",
        leave_request.pk,
        locked_employee.pk,
        kind,
        days,
    )
    return leave_request


@transaction.atomic
def decide_leave_request(
    request_id: int,
    command: DecisionCommand,
    *,
    actor_user,
    policy: ApprovalPolicy | None = None,
    notifier: HrNotifier | None = None,
) -> LeaveRequest:
    """Registra la decisión del jefe o el visto bueno del director sobre una solicitud."""
    active_policy = _default_policy(policy)
    active_notifier = _default_notifier(notifier)
    choice = DecisionChoice(command.decision)
    clean_note = command.note.strip()
    if choice == DecisionChoice.REJECT and not clean_note:
        raise LeaveDomainError("Indica el motivo del rechazo.")

    employee_id = LeaveRequest.objects.values_list("employee_id", flat=True).get(pk=request_id)
    locked_employee = Employee.objects.select_for_update(of=("self",)).get(pk=employee_id)
    leave_request = (
        LeaveRequest.objects.select_for_update()
        .select_related("employee")
        .get(pk=request_id)
    )

    previous_status = leave_request.status
    outcome = resolve_decision(previous_status, choice, kind=leave_request.kind)

    authorized = (
        active_policy.can_manager_review(actor_user, locked_employee)
        if outcome.stage == ApprovalStage.MANAGER
        else active_policy.can_director_review(actor_user, locked_employee)
    )
    if not authorized:
        raise ApprovalPermissionError("No tienes autorización para resolver esta etapa.")

    leave_request.status = outcome.next_status
    leave_request.save(update_fields=("status", "updated_at"))

    apply_balance_effect(
        locked_employee,
        effect=outcome.balance_effect,
        days=leave_request.days_requested,
        actor=actor_user,
        leave_request=leave_request,
        note=clean_note or f"{outcome.action.value} en solicitud #{leave_request.pk}",
    )

    ApprovalEvent.objects.create(
        leave_request=leave_request,
        stage=outcome.stage,
        action=outcome.action,
        from_status=previous_status,
        to_status=outcome.next_status,
        actor=actor_user,
        note=clean_note,
    )

    if outcome.notification_event is not None:
        active_notifier.notify(
            leave_request,
            outcome.notification_event,
            actor_user,
            note=clean_note,
        )

    logger.info(
        "leave_request_decided request=%s stage=%s action=%s from=%s to=%s actor=%s",
        leave_request.pk,
        outcome.stage,
        outcome.action,
        previous_status,
        outcome.next_status,
        actor_user.pk,
    )
    return leave_request


@transaction.atomic
def cancel_leave_request(
    request_id: int,
    command: CancelCommand,
    *,
    actor_user,
    policy: ApprovalPolicy | None = None,
    notifier: HrNotifier | None = None,
    clock: Clock | None = None,
) -> LeaveRequest:
    """Cancela una solicitud pendiente o aprobada, ajusta saldo y notifica a RH si aplica."""
    clean_reason = command.reason.strip()
    if not clean_reason:
        raise LeaveDomainError("Indica el motivo de la cancelación.")

    active_policy = _default_policy(policy)
    active_notifier = _default_notifier(notifier)
    active_clock = _default_clock(clock)

    employee_id = LeaveRequest.objects.values_list("employee_id", flat=True).get(pk=request_id)
    locked_employee = Employee.objects.select_for_update(of=("self",)).get(pk=employee_id)
    leave_request = (
        LeaveRequest.objects.select_for_update()
        .select_related("employee")
        .get(pk=request_id)
    )

    previous_status = leave_request.status
    if LeaveStatus(previous_status) not in ACTIVE_LEAVE_STATUSES:
        raise InvalidTransitionError("Solo se pueden cancelar solicitudes pendientes o aprobadas.")

    stage = active_policy.cancellation_stage(actor_user, leave_request, active_clock.today())
    if stage is None:
        raise CancellationNotAllowedError(
            "No es posible cancelar esta solicitud en la fecha o con tu rol actual."
        )

    outcome = resolve_cancellation(previous_status, kind=leave_request.kind, stage=stage)

    leave_request.status = outcome.next_status
    leave_request.save(update_fields=("status", "updated_at"))

    apply_balance_effect(
        locked_employee,
        effect=outcome.balance_effect,
        days=leave_request.days_requested,
        actor=actor_user,
        leave_request=leave_request,
        note=clean_reason,
    )

    ApprovalEvent.objects.create(
        leave_request=leave_request,
        stage=outcome.stage,
        action=outcome.action,
        from_status=previous_status,
        to_status=outcome.next_status,
        actor=actor_user,
        note=clean_reason,
    )

    if outcome.notification_event is not None:
        active_notifier.notify(
            leave_request,
            outcome.notification_event,
            actor_user,
            note=clean_reason,
        )

    logger.info(
        "leave_request_cancelled request=%s stage=%s from=%s actor=%s",
        leave_request.pk,
        stage,
        previous_status,
        actor_user.pk,
    )
    return leave_request
