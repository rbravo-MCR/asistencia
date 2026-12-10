import uuid

from django.db import models


class AttendanceCredential(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    employee = models.OneToOneField(
        "employees.Employee",
        on_delete=models.PROTECT,
        related_name="attendance_credential",
    )

    pin_hash = models.CharField(
        max_length=255,
    )

    pin_lookup = models.CharField(
        max_length=64,
        unique=True,
    )

    failed_attempts = models.PositiveIntegerField(
        default=0,
    )

    locked_until = models.DateTimeField(
        null=True,
        blank=True,
    )

    is_active = models.BooleanField(
        default=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        db_table = "attendance_credentials"
        verbose_name = "Credencial de asistencia"
        verbose_name_plural = "Credenciales de asistencia"

    def __str__(self) -> str:
        return f"Credencial {self.employee_id}"
