import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from .categories import EmploymentCategory


class Employee(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="employee",
    )

    department = models.ForeignKey(
        "departments.Department",
        on_delete=models.PROTECT,
        related_name="employees",
    )

    employee_number = models.CharField(
        max_length=30,
        unique=True,
    )

    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=150)

    birth_date = models.DateField("Fecha de nacimiento", null=True, blank=True)
    address = models.CharField("Dirección", max_length=350, blank=True)
    rfc = models.CharField("RFC", max_length=13, blank=True)
    mobile = models.CharField("Número de celular", max_length=16, blank=True)
    nss = models.CharField("Número de seguridad social (IMSS)", max_length=11, blank=True)
    clabe = models.CharField("CLABE interbancaria", max_length=18, blank=True)
    bank = models.CharField("Banco", max_length=100, blank=True)
    position = models.ForeignKey(
        "positions.Position", verbose_name="Puesto", null=True, blank=True, on_delete=models.PROTECT
    )
    manager = models.ForeignKey(
        "self",
        verbose_name="Jefe inmediato",
        null=True,
        blank=True,
        related_name="direct_reports",
        on_delete=models.PROTECT,
    )

    category = models.CharField(
        max_length=20,
        choices=EmploymentCategory.choices,
    )

    hired_at = models.DateField()

    is_active = models.BooleanField(default=True)
    requires_attendance = models.BooleanField(default=True)

    attendance_exemption_reason = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "employees"
        ordering = ["last_name", "first_name", "id"]

        constraints = [
            models.UniqueConstraint(
                fields=["rfc"], condition=~Q(rfc=""), name="employee_rfc_unique"
            ),
            models.UniqueConstraint(
                fields=["nss"], condition=~Q(nss=""), name="employee_nss_unique"
            ),
            models.CheckConstraint(
                condition=~Q(manager=models.F("id")), name="employee_not_own_manager"
            ),
            models.CheckConstraint(
                condition=(Q(requires_attendance=True) | ~Q(attendance_exemption_reason="")),
                name="employee_exemption_requires_reason",
            ),
        ]

        verbose_name = "Empleado"
        verbose_name_plural = "Empleados"

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    def __str__(self) -> str:
        return f"{self.employee_number} - {self.full_name}"
