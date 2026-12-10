from django.conf import settings
from django.db import models

from .domain.modality import MODALITY_LABELS, WorkModality


class ShiftSlot(models.Model):
    label = models.CharField("Nombre del turno", max_length=60)
    date = models.DateField("Fecha", db_index=True)
    start = models.TimeField("Entrada")
    end = models.TimeField("Salida")

    class Meta:
        ordering = ("date", "start", "label", "pk")
        constraints = (
            models.CheckConstraint(
                condition=~models.Q(start=models.F("end")), name="planning_slot_duration"
            ),
            models.UniqueConstraint(
                fields=("date", "start", "end", "label"), name="planning_slot_unique"
            ),
        )

    def __str__(self):
        next_day = " (+1 día)" if self.overnight else ""
        return f"{self.label} · {self.start:%H:%M} - {self.end:%H:%M}{next_day}"

    @property
    def overnight(self):
        return self.end < self.start


class ShiftAssignment(models.Model):
    slot = models.ForeignKey(ShiftSlot, on_delete=models.PROTECT, null=True, blank=True)
    employee = models.ForeignKey("employees.Employee", on_delete=models.PROTECT)
    date = models.DateField("Fecha")
    modality = models.CharField("Modalidad", max_length=16, choices=MODALITY_LABELS)
    on_call = models.BooleanField("Guardia", default=False)

    class Meta:
        permissions = (("assign_shifts", "Puede asignar turnos a empleados de su alcance"),)
        constraints = (
            models.UniqueConstraint(
                fields=["employee", "date"], name="planning_employee_day_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(modality__in=[mode.value for mode in WorkModality]),
                name="planning_valid_modality",
            ),
        )


class ShiftChange(models.Model):
    employee = models.ForeignKey("employees.Employee", on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    date = models.DateField("Fecha de la jornada")
    before = models.JSONField(null=True)
    after = models.JSONField(null=True)
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-changed_at", "-pk")
        indexes = (models.Index(fields=("employee", "-changed_at")),)
