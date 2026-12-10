import logging

from django.db import transaction
from django.utils import timezone

from apps.access_control.policies.approvals import is_hr_user
from apps.leaves.domain.workflow import ApprovalPermissionError, NotificationEvent
from apps.leaves.models import HrNotification

logger = logging.getLogger(__name__)


def _format_message(leave_request, event: NotificationEvent) -> str:
    days_label = "día" if leave_request.days_requested == 1 else "días"
    period = f"{leave_request.start_date:%d/%m/%Y} al {leave_request.end_date:%d/%m/%Y}"
    prefix = (
        "Solicitud aprobada"
        if event == NotificationEvent.APPROVED
        else "Solicitud aprobada cancelada"
    )
    return (
        f"{prefix}: {leave_request.get_kind_display()} de {leave_request.employee.full_name} "
        f"({period}, {leave_request.days_requested} {days_label})."
    )


class DatabaseHrNotifier:
    """Adaptador persistente de notificaciones a Recursos Humanos."""

    def notify(
        self,
        leave_request,
        event: NotificationEvent,
        actor_user,
        note: str = "",
    ) -> HrNotification:
        notification, created = HrNotification.objects.get_or_create(
            leave_request=leave_request,
            event=event,
            defaults={
                "message": _format_message(leave_request, event),
                "triggered_by": actor_user,
            },
        )
        logger.info(
            "hr_notification_emitted notification=%s request=%s event=%s created=%s",
            notification.pk,
            leave_request.pk,
            event,
            created,
        )
        return notification


@transaction.atomic
def acknowledge_hr_notification(notification_id: int, *, actor_user, now=None) -> HrNotification:
    """Marca una notificación de RH como enterada."""
    if not is_hr_user(actor_user):
        raise ApprovalPermissionError("Solo Recursos Humanos puede confirmar esta notificación.")
    notification = HrNotification.objects.select_for_update().get(pk=notification_id)
    if notification.acknowledged_at is None:
        notification.acknowledged_by = actor_user
        notification.acknowledged_at = timezone.now() if now is None else now
        notification.save(update_fields=("acknowledged_by", "acknowledged_at"))
        logger.info(
            "hr_notification_acknowledged notification=%s actor=%s",
            notification.pk,
            actor_user.pk,
        )
    return notification
