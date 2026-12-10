import uuid

from django.db import models
from django.db.models.functions import Lower


class Department(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    name = models.CharField(
        max_length=100,
    )

    is_active = models.BooleanField("Estado", default=True, null=True, blank=True)

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        db_table = "departments"
        ordering = ["name", "id"]

        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                name="department_name_ci_unique",
            ),
        ]

        verbose_name = "Departamento"
        verbose_name_plural = "Departamentos"

    def __str__(self) -> str:
        return self.name
