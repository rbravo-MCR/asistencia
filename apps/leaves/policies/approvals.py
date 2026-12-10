from datetime import date

from apps.access_control.policies.approvals import (
    get_active_employee,
    get_reviewable_employees,
    is_director_user,
    is_hr_user,
)
from apps.leaves.domain.workflow import ACTIVE_LEAVE_STATUSES, ApprovalStage, LeaveStatus


class DjangoApprovalPolicy:
    """Política de autorización para solicitudes de vacaciones y permisos."""

    def can_manager_review(self, actor_user, employee) -> bool:
        if not getattr(actor_user, "is_authenticated", False) or not actor_user.is_active:
            return False
        if employee.user_id == actor_user.pk:
            return False
        if actor_user.is_superuser:
            return True
        actor_employee = get_active_employee(actor_user)
        if actor_employee is None:
            return False
        return get_reviewable_employees(actor_employee).filter(pk=employee.pk).exists()

    def can_director_review(self, actor_user, employee) -> bool:
        if not getattr(actor_user, "is_authenticated", False) or not actor_user.is_active:
            return False
        if employee.user_id == actor_user.pk:
            return False
        return is_director_user(actor_user)

    def cancellation_stage(self, actor_user, leave_request, today: date) -> ApprovalStage | None:
        if not getattr(actor_user, "is_authenticated", False) or not actor_user.is_active:
            return None
        if LeaveStatus(leave_request.status) not in ACTIVE_LEAVE_STATUSES:
            return None
        is_owner = (
            leave_request.employee.user_id == actor_user.pk
            and leave_request.employee.is_active
        )
        if is_owner:
            if leave_request.status != LeaveStatus.APPROVED or today < leave_request.start_date:
                return ApprovalStage.EMPLOYEE
            # Si el dueño además es RH, puede cancelar como RH en fecha iniciada.
        if is_hr_user(actor_user):
            return ApprovalStage.HR
        return None

    def can_view(self, actor_user, leave_request) -> bool:
        if not getattr(actor_user, "is_authenticated", False) or not actor_user.is_active:
            return False
        if leave_request.employee.user_id == actor_user.pk and leave_request.employee.is_active:
            return True
        if is_hr_user(actor_user) or is_director_user(actor_user):
            return True
        return self.can_manager_review(actor_user, leave_request.employee)


def available_approval_scopes(user) -> list[str]:
    """Devuelve las pestañas disponibles en la bandeja de aprobaciones para el usuario."""
    if not getattr(user, "is_authenticated", False) or not user.is_active:
        return []
    scopes: list[str] = []
    actor_employee = get_active_employee(user)
    if user.is_superuser or (
        actor_employee is not None and get_reviewable_employees(actor_employee).exists()
    ):
        scopes.append("manager")
    if is_director_user(user):
        scopes.append("director")
    if is_hr_user(user):
        scopes.append("hr")
    return scopes
