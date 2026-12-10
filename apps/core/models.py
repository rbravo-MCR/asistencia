from datetime import time

from django.conf import settings
from django.db import models


class OperationalPolicy(models.Model):
    """Parámetros globales de horarios y políticas operativas (registro único pk=1)."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    ordinary_onsite_start = models.TimeField("Entrada presencial ordinaria", default=time(8, 0))
    ordinary_onsite_end = models.TimeField("Salida presencial ordinaria", default=time(17, 0))
    administrative_absence_cutoff = models.TimeField(
        "Corte administrativo de falta",
        default=time(8, 30),
        help_text="Hora a partir de la cual una entrada administrativa presencial ordinaria genera falta justificable.",
    )
    pin_max_attempts = models.PositiveSmallIntegerField(
        "Intentos máximos de PIN",
        default=5,
    )
    pin_lock_minutes = models.PositiveSmallIntegerField(
        "Minutos de bloqueo de PIN",
        default=15,
    )
    default_center_radius_m = models.PositiveIntegerField(
        "Radio GPS por defecto (m)",
        default=10,
    )
    default_center_max_accuracy_m = models.PositiveIntegerField(
        "Precisión GPS máxima por defecto (m)",
        default=10,
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="operational_policy_updates",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = (
            models.CheckConstraint(condition=models.Q(id=1), name="core_policy_singleton"),
            models.CheckConstraint(
                condition=models.Q(ordinary_onsite_end__gt=models.F("ordinary_onsite_start")),
                name="core_policy_valid_onsite_hours",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    administrative_absence_cutoff__gte=models.F("ordinary_onsite_start")
                ),
                name="core_policy_valid_cutoff",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    pin_max_attempts__gte=1,
                    pin_lock_minutes__gte=1,
                    default_center_radius_m__gte=1,
                    default_center_max_accuracy_m__gte=1,
                ),
                name="core_policy_positive_limits",
            ),
        )
        verbose_name = "Política operativa"
        verbose_name_plural = "Políticas operativas"

    def __str__(self) -> str:
        return (
            f"Presencial {self.ordinary_onsite_start:%H:%M}-{self.ordinary_onsite_end:%H:%M} · "
            f"Corte {self.administrative_absence_cutoff:%H:%M}"
        )
