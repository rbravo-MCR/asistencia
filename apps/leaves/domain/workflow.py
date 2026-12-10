from dataclasses import dataclass
from enum import StrEnum


class LeaveDomainError(Exception):
    """Error base del dominio de vacaciones y permisos."""


class InvalidDateRangeError(LeaveDomainError):
    """El rango de fechas solicitado no es válido."""


class InsufficientBalanceError(LeaveDomainError):
    """El empleado no tiene saldo suficiente de vacaciones."""


class OverlappingLeaveError(LeaveDomainError):
    """Ya existe una solicitud activa que se traslapa con las fechas."""


class InvalidTransitionError(LeaveDomainError):
    """La transición de estado solicitada no es válida para el estado actual."""


class ApprovalPermissionError(LeaveDomainError):
    """El usuario no tiene facultad para ejecutar la acción solicitada."""


class CancellationNotAllowedError(LeaveDomainError):
    """La solicitud no puede cancelarse en las condiciones actuales."""


class LeaveKind(StrEnum):
    VACATION = "VACATION"
    PERMIT = "PERMIT"


LEAVE_KIND_LABELS: dict[str, str] = {
    LeaveKind.VACATION: "Vacaciones",
    LeaveKind.PERMIT: "Permiso",
}


class PermitType(StrEnum):
    PERSONAL = "PERSONAL"
    MEDICAL = "MEDICAL"
    BEREAVEMENT = "BEREAVEMENT"
    FAMILY = "FAMILY"
    UNPAID = "UNPAID"
    OTHER = "OTHER"


PERMIT_TYPE_LABELS: dict[str, str] = {
    PermitType.PERSONAL: "Asunto personal",
    PermitType.MEDICAL: "Cita médica",
    PermitType.BEREAVEMENT: "Duelo",
    PermitType.FAMILY: "Paternidad / maternidad",
    PermitType.UNPAID: "Sin goce de sueldo",
    PermitType.OTHER: "Otro",
}


class LeaveStatus(StrEnum):
    PENDING_MANAGER = "PENDING_MANAGER"
    PENDING_DIRECTOR = "PENDING_DIRECTOR"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


LEAVE_STATUS_LABELS: dict[str, str] = {
    LeaveStatus.PENDING_MANAGER: "Pendiente de jefe",
    LeaveStatus.PENDING_DIRECTOR: "Pendiente de dirección",
    LeaveStatus.APPROVED: "Aprobada",
    LeaveStatus.REJECTED: "Rechazada",
    LeaveStatus.CANCELLED: "Cancelada",
}

ACTIVE_LEAVE_STATUSES: frozenset[LeaveStatus] = frozenset(
    {
        LeaveStatus.PENDING_MANAGER,
        LeaveStatus.PENDING_DIRECTOR,
        LeaveStatus.APPROVED,
    }
)

PENDING_LEAVE_STATUSES: frozenset[LeaveStatus] = frozenset(
    {
        LeaveStatus.PENDING_MANAGER,
        LeaveStatus.PENDING_DIRECTOR,
    }
)


class DecisionChoice(StrEnum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"


class ApprovalAction(StrEnum):
    SUBMITTED = "SUBMITTED"
    MANAGER_APPROVED = "MANAGER_APPROVED"
    DIRECTOR_APPROVED = "DIRECTOR_APPROVED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


APPROVAL_ACTION_LABELS: dict[str, str] = {
    ApprovalAction.SUBMITTED: "Solicitud enviada",
    ApprovalAction.MANAGER_APPROVED: "Autorizada por jefe",
    ApprovalAction.DIRECTOR_APPROVED: "Visto bueno de dirección",
    ApprovalAction.REJECTED: "Rechazada",
    ApprovalAction.CANCELLED: "Cancelada",
}


class ApprovalStage(StrEnum):
    EMPLOYEE = "EMPLOYEE"
    MANAGER = "MANAGER"
    DIRECTOR = "DIRECTOR"
    HR = "HR"


APPROVAL_STAGE_LABELS: dict[str, str] = {
    ApprovalStage.EMPLOYEE: "Empleado",
    ApprovalStage.MANAGER: "Jefatura",
    ApprovalStage.DIRECTOR: "Dirección",
    ApprovalStage.HR: "Recursos Humanos",
}


class BalanceEffect(StrEnum):
    NONE = "NONE"
    RESERVE = "RESERVE"
    RELEASE = "RELEASE"
    CONSUME = "CONSUME"
    REFUND = "REFUND"


class NotificationEvent(StrEnum):
    APPROVED = "APPROVED"
    CANCELLED = "CANCELLED"


NOTIFICATION_EVENT_LABELS: dict[str, str] = {
    NotificationEvent.APPROVED: "Solicitud aprobada",
    NotificationEvent.CANCELLED: "Solicitud aprobada cancelada",
}


@dataclass(frozen=True)
class LeaveKindPolicy:
    affects_balance: bool
    requires_permit_type: bool
    max_calendar_span: int = 60


LEAVE_KIND_POLICIES: dict[LeaveKind, LeaveKindPolicy] = {
    LeaveKind.VACATION: LeaveKindPolicy(affects_balance=True, requires_permit_type=False),
    LeaveKind.PERMIT: LeaveKindPolicy(affects_balance=False, requires_permit_type=True),
}


def policy_for_kind(kind: str | LeaveKind) -> LeaveKindPolicy:
    return LEAVE_KIND_POLICIES[LeaveKind(kind)]


@dataclass(frozen=True)
class TransitionOutcome:
    next_status: LeaveStatus
    stage: ApprovalStage
    action: ApprovalAction
    balance_effect: BalanceEffect
    notification_event: NotificationEvent | None = None


_DECISION_TABLE: dict[tuple[LeaveStatus, DecisionChoice], tuple[LeaveStatus, ApprovalStage, ApprovalAction, BalanceEffect, NotificationEvent | None]] = {
    (LeaveStatus.PENDING_MANAGER, DecisionChoice.APPROVE): (
        LeaveStatus.PENDING_DIRECTOR,
        ApprovalStage.MANAGER,
        ApprovalAction.MANAGER_APPROVED,
        BalanceEffect.NONE,
        None,
    ),
    (LeaveStatus.PENDING_MANAGER, DecisionChoice.REJECT): (
        LeaveStatus.REJECTED,
        ApprovalStage.MANAGER,
        ApprovalAction.REJECTED,
        BalanceEffect.RELEASE,
        None,
    ),
    (LeaveStatus.PENDING_DIRECTOR, DecisionChoice.APPROVE): (
        LeaveStatus.APPROVED,
        ApprovalStage.DIRECTOR,
        ApprovalAction.DIRECTOR_APPROVED,
        BalanceEffect.CONSUME,
        NotificationEvent.APPROVED,
    ),
    (LeaveStatus.PENDING_DIRECTOR, DecisionChoice.REJECT): (
        LeaveStatus.REJECTED,
        ApprovalStage.DIRECTOR,
        ApprovalAction.REJECTED,
        BalanceEffect.RELEASE,
        None,
    ),
}


def resolve_decision(
    current_status: str | LeaveStatus,
    decision: str | DecisionChoice,
    *,
    kind: str | LeaveKind,
) -> TransitionOutcome:
    """Calcula la transición y efecto en saldo de una decisión de aprobación."""
    status = LeaveStatus(current_status)
    choice = DecisionChoice(decision)
    rule = _DECISION_TABLE.get((status, choice))
    if rule is None:
        raise InvalidTransitionError(
            "La solicitud no admite decisiones en su estado actual."
        )
    next_status, stage, action, raw_effect, notification = rule
    effect = raw_effect if policy_for_kind(kind).affects_balance else BalanceEffect.NONE
    return TransitionOutcome(
        next_status=next_status,
        stage=stage,
        action=action,
        balance_effect=effect,
        notification_event=notification,
    )


def resolve_cancellation(
    current_status: str | LeaveStatus,
    *,
    kind: str | LeaveKind,
    stage: ApprovalStage,
) -> TransitionOutcome:
    """Calcula la transición y efecto en saldo al cancelar una solicitud."""
    status = LeaveStatus(current_status)
    if status not in ACTIVE_LEAVE_STATUSES:
        raise InvalidTransitionError("Solo se pueden cancelar solicitudes pendientes o aprobadas.")
    affects = policy_for_kind(kind).affects_balance
    if status == LeaveStatus.APPROVED:
        effect = BalanceEffect.REFUND if affects else BalanceEffect.NONE
        notification = NotificationEvent.CANCELLED
    else:
        effect = BalanceEffect.RELEASE if affects else BalanceEffect.NONE
        notification = None
    return TransitionOutcome(
        next_status=LeaveStatus.CANCELLED,
        stage=stage,
        action=ApprovalAction.CANCELLED,
        balance_effect=effect,
        notification_event=notification,
    )
