from django.db import models

from apps.planning.domain.modality import MODALITY_LABELS, WorkModality


class WorkCenter(models.Model):
    name = models.CharField("Nombre", max_length=120, unique=True)
    latitude = models.FloatField("Latitud")
    longitude = models.FloatField("Longitud")
    radius_m = models.PositiveIntegerField("Radio en metros", default=10)
    max_accuracy_m = models.PositiveIntegerField("Precisión máxima en metros", default=10)
    is_active = models.BooleanField("Activo", default=True)
    employees = models.ManyToManyField("employees.Employee", related_name="attendance_centers")

    class Meta:
        ordering = ("name",)
        constraints = (
            models.CheckConstraint(
                condition=models.Q(latitude__range=(-90, 90), longitude__range=(-180, 180)),
                name="attendance_center_coordinates",
            ),
            models.CheckConstraint(
                condition=models.Q(radius_m__gt=0, max_accuracy_m__gt=0),
                name="attendance_center_positive_limits",
            ),
        )

    def __str__(self):
        return self.name


class Punch(models.Model):
    class Kind(models.TextChoices):
        IN = "IN", "Entrada"
        OUT = "OUT", "Salida"

    employee = models.ForeignKey("employees.Employee", on_delete=models.PROTECT)
    date = models.DateField("Fecha de la jornada")
    slot = models.ForeignKey("planning.ShiftSlot", on_delete=models.PROTECT)
    modality = models.CharField(max_length=16, choices=MODALITY_LABELS)
    on_call = models.BooleanField("Guardia", default=False)
    kind = models.CharField(max_length=3, choices=Kind.choices)
    occurred_at = models.DateTimeField("Hora del marcaje")
    center = models.ForeignKey(WorkCenter, null=True, blank=True, on_delete=models.PROTECT)
    distance_m = models.FloatField(null=True, blank=True)
    accuracy_m = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ("-date", "-occurred_at", "-pk")
        constraints = (
            models.UniqueConstraint(
                fields=("employee", "date", "kind"), name="attendance_punch_employee_day_kind"
            ),
            models.CheckConstraint(
                condition=models.Q(kind__in=("IN", "OUT")), name="attendance_punch_valid_kind"
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        modality=WorkModality.HOME_OFFICE,
                        center__isnull=True,
                        distance_m__isnull=True,
                        accuracy_m__isnull=True,
                    )
                    | models.Q(
                        modality=WorkModality.ONSITE,
                        center__isnull=False,
                        distance_m__isnull=False,
                        accuracy_m__isnull=False,
                        distance_m__gte=0,
                        accuracy_m__gt=0,
                    )
                ),
                name="attendance_punch_evidence_by_modality",
            ),
        )
