from django.conf import settings
from django.db import models


class VacationBalance(models.Model):
    employee = models.OneToOneField(
        "employees.Employee",
        on_delete=models.PROTECT,
        related_name="vacation_balance",
    )
    available_days = models.PositiveIntegerField("Días disponibles", default=0)
    reserved_days = models.PositiveIntegerField("Días en trámite", default=0)
    used_days = models.PositiveIntegerField("Días utilizados", default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("employee__last_name", "employee__first_name", "pk")
        constraints = (
            models.CheckConstraint(
                condition=models.Q(available_days__gte=0, reserved_days__gte=0, used_days__gte=0),
                name="leaves_balance_non_negative",
            ),
        )
        verbose_name = "Saldo de vacaciones"
        verbose_name_plural = "Saldos de vacaciones"

    def __str__(self) -> str:
        return (
            f"{self.employee} · disp: {self.available_days}, "
            f"en trámite: {self.reserved_days}, usados: {self.used_days}"
        )


class BalanceMovementKind(models.TextChoices):
    GRANT = "GRANT", "Asignación de días"
    ADJUSTMENT = "ADJUSTMENT", "Ajuste de saldo"
    RESERVE = "RESERVE", "Reserva por solicitud"
    RELEASE = "RELEASE", "Liberación de reserva"
    CONSUME = "CONSUME", "Descuento por aprobación"
    REFUND = "REFUND", "Devolución por cancelación"


class BalanceMovement(models.Model):
    Kind = BalanceMovementKind

    balance = models.ForeignKey(
        VacationBalance,
        on_delete=models.PROTECT,
        related_name="movements",
    )
    employee = models.ForeignKey(
        "employees.Employee",
        on_delete=models.PROTECT,
        related_name="vacation_movements",
    )
    leave_request = models.ForeignKey(
        "leaves.LeaveRequest",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="balance_movements",
    )
    kind = models.CharField("Movimiento", max_length=16, choices=BalanceMovementKind.choices)
    delta_available = models.IntegerField("Cambio en disponibles", default=0)
    delta_reserved = models.IntegerField("Cambio en trámite", default=0)
    delta_used = models.IntegerField("Cambio en utilizados", default=0)
    available_after = models.PositiveIntegerField("Disponibles después")
    reserved_after = models.PositiveIntegerField("En trámite después")
    used_after = models.PositiveIntegerField("Utilizados después")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="vacation_balance_movements",
    )
    note = models.TextField("Nota", max_length=500, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        indexes = (
            models.Index(fields=("employee", "-created_at")),
            models.Index(fields=("leave_request", "created_at")),
        )
        constraints = (
            models.CheckConstraint(
                condition=models.Q(kind__in=BalanceMovementKind.values),
                name="leaves_valid_movement_kind",
            ),
            models.CheckConstraint(
                condition=~models.Q(delta_available=0, delta_reserved=0, delta_used=0),
                name="leaves_movement_nonzero",
            ),
        )
        verbose_name = "Movimiento de saldo"
        verbose_name_plural = "Movimientos de saldo"

    def __str__(self) -> str:
        return f"{self.get_kind_display()} ({self.employee_id}) · disp={self.available_after}"
