from django.conf import settings
from django.db import models

from apps.planning.domain.modality import MODALITY_LABELS


class IncidentKind(models.TextChoices):
    LATE = "LATE", "Retardo"
    ABSENCE = "ABSENCE", "Falta"
    MISSING_EXIT = "MISSING_EXIT", "Salida sin registro"


class Justification(models.Model):
    class Decision(models.TextChoices):
        PENDING = "PENDING", "Pendiente de revisión"
        APPROVED = "APPROVED", "Justificada"
        REJECTED = "REJECTED", "Rechazada"

    employee = models.ForeignKey("employees.Employee", on_delete=models.PROTECT)
    date = models.DateField("Fecha de la jornada")
    kind = models.CharField(max_length=12, choices=IncidentKind.choices)
    slot = models.ForeignKey("planning.ShiftSlot", on_delete=models.PROTECT)
    modality = models.CharField(max_length=16, choices=MODALITY_LABELS)
    on_call = models.BooleanField("Guardia", default=False)
    entry = models.ForeignKey(
        "attendance.Punch", null=True, on_delete=models.PROTECT, related_name="entry_justifications"
    )
    reason = models.TextField(max_length=1000)
    submitted_at = models.DateTimeField(auto_now_add=True)
    decision = models.CharField(max_length=8, choices=Decision.choices, default=Decision.PENDING)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)
    reviewed_at = models.DateTimeField(null=True)
    note = models.TextField(max_length=1000, blank=True)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("employee", "date", "kind"), name="attendance_justification_once"
            ),
            models.CheckConstraint(
                condition=models.Q(kind__in=IncidentKind.values),
                name="attendance_valid_incident_kind",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(decision="PENDING", reviewed_by__isnull=True, reviewed_at__isnull=True)
                    | models.Q(
                        decision__in=("APPROVED", "REJECTED"),
                        reviewed_by__isnull=False,
                        reviewed_at__isnull=False,
                    )
                ),
                name="attendance_justification_review_state",
            ),
        )
