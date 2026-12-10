from django.conf import settings
from django.db import models

from apps.leaves.domain.workflow import (
    APPROVAL_ACTION_LABELS,
    APPROVAL_STAGE_LABELS,
    LEAVE_KIND_LABELS,
    LEAVE_STATUS_LABELS,
    NOTIFICATION_EVENT_LABELS,
    PERMIT_TYPE_LABELS,
    LeaveKind,
    LeaveStatus,
)


class Holiday(models.Model):
    date = models.DateField("Fecha", unique=True)
    name = models.CharField("Descripción", max_length=120)
    is_active = models.BooleanField("Activo", default=True)

    class Meta:
        ordering = ("date",)
        verbose_name = "Día festivo"
        verbose_name_plural = "Días festivos"

    def __str__(self) -> str:
        return f"{self.date:%d/%m/%Y} · {self.name}"


class LeaveRequest(models.Model):
    employee = models.ForeignKey(
        "employees.Employee",
        on_delete=models.PROTECT,
        related_name="leave_requests",
    )
    kind = models.CharField("Tipo", max_length=16, choices=LEAVE_KIND_LABELS)
    permit_type = models.CharField(
        "Tipo de permiso",
        max_length=16,
        choices=PERMIT_TYPE_LABELS,
        blank=True,
        default="",
    )
    start_date = models.DateField("Fecha de inicio")
    end_date = models.DateField("Fecha de término")
    days_requested = models.PositiveIntegerField("Días solicitados")
    reason = models.TextField("Motivo", max_length=1000)
    status = models.CharField(
        "Estado",
        max_length=20,
        choices=LEAVE_STATUS_LABELS,
        default=LeaveStatus.PENDING_MANAGER,
    )
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="submitted_leave_requests",
    )
    submitted_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-submitted_at", "-pk")
        permissions = (
            (
                "director_approve_leaverequest",
                "Puede dar visto bueno de dirección a solicitudes",
            ),
            (
                "manage_hr_leaves",
                "Puede consultar notificaciones y saldos de vacaciones en RH",
            ),
        )
        indexes = (
            models.Index(fields=("employee", "status", "start_date")),
            models.Index(fields=("status", "-submitted_at")),
        )
        constraints = (
            models.CheckConstraint(
                condition=models.Q(end_date__gte=models.F("start_date")),
                name="leaves_valid_date_order",
            ),
            models.CheckConstraint(
                condition=models.Q(days_requested__gte=1),
                name="leaves_positive_days",
            ),
            models.CheckConstraint(
                condition=models.Q(kind__in=list(LEAVE_KIND_LABELS)),
                name="leaves_valid_kind",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=list(LEAVE_STATUS_LABELS)),
                name="leaves_valid_status",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(kind=LeaveKind.VACATION, permit_type="")
                    | models.Q(kind=LeaveKind.PERMIT, permit_type__in=list(PERMIT_TYPE_LABELS))
                ),
                name="leaves_permit_type_consistency",
            ),
        )
        verbose_name = "Solicitud de ausencia"
        verbose_name_plural = "Solicitudes de ausencia"

    def __str__(self) -> str:
        return (
            f"{self.get_kind_display()} · {self.employee} · "
            f"{self.start_date:%d/%m/%Y} - {self.end_date:%d/%m/%Y}"
        )


class ApprovalEvent(models.Model):
    leave_request = models.ForeignKey(
        LeaveRequest,
        on_delete=models.PROTECT,
        related_name="events",
    )
    stage = models.CharField("Etapa", max_length=16, choices=APPROVAL_STAGE_LABELS)
    action = models.CharField("Acción", max_length=20, choices=APPROVAL_ACTION_LABELS)
    from_status = models.CharField(
        "Estado anterior",
        max_length=20,
        choices=LEAVE_STATUS_LABELS,
        blank=True,
        default="",
    )
    to_status = models.CharField("Estado nuevo", max_length=20, choices=LEAVE_STATUS_LABELS)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="leave_approval_events",
    )
    note = models.TextField("Comentario", max_length=1000, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "pk")
        indexes = (models.Index(fields=("leave_request", "created_at")),)
        constraints = (
            models.CheckConstraint(
                condition=models.Q(stage__in=list(APPROVAL_STAGE_LABELS)),
                name="leaves_valid_event_stage",
            ),
            models.CheckConstraint(
                condition=models.Q(action__in=list(APPROVAL_ACTION_LABELS)),
                name="leaves_valid_event_action",
            ),
            models.CheckConstraint(
                condition=models.Q(to_status__in=list(LEAVE_STATUS_LABELS)),
                name="leaves_valid_event_to_status",
            ),
        )
        verbose_name = "Evento de aprobación"
        verbose_name_plural = "Eventos de aprobación"

    def __str__(self) -> str:
        return f"#{self.leave_request_id} · {self.get_action_display()}"


class HrNotification(models.Model):
    leave_request = models.ForeignKey(
        LeaveRequest,
        on_delete=models.PROTECT,
        related_name="hr_notifications",
    )
    event = models.CharField("Evento", max_length=16, choices=NOTIFICATION_EVENT_LABELS)
    message = models.CharField("Mensaje", max_length=300)
    triggered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="triggered_hr_notifications",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    acknowledged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="acknowledged_hr_notifications",
    )
    acknowledged_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        indexes = (models.Index(fields=("acknowledged_at", "-created_at")),)
        constraints = (
            models.UniqueConstraint(
                fields=("leave_request", "event"),
                name="leaves_hr_notification_once_per_event",
            ),
            models.CheckConstraint(
                condition=models.Q(event__in=list(NOTIFICATION_EVENT_LABELS)),
                name="leaves_valid_hr_notification_event",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(acknowledged_by__isnull=True, acknowledged_at__isnull=True)
                    | models.Q(acknowledged_by__isnull=False, acknowledged_at__isnull=False)
                ),
                name="leaves_hr_notification_ack_state",
            ),
        )
        verbose_name = "Notificación a RH"
        verbose_name_plural = "Notificaciones a RH"

    @property
    def is_acknowledged(self) -> bool:
        return self.acknowledged_at is not None

    def __str__(self) -> str:
        return f"RH · #{self.leave_request_id} · {self.get_event_display()}"
