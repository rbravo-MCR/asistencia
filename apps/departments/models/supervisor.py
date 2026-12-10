from django.conf import settings
from django.db import models


class DepartmentSupervisor(models.Model):
    employee = models.ForeignKey(
        "employees.Employee",
        on_delete=models.CASCADE,
        related_name="department_supervisions",
    )

    department = models.ForeignKey(
        "departments.Department",
        on_delete=models.CASCADE,
        related_name="supervisor_assignments",
    )

    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="department_supervisor_assignments",
    )

    assigned_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "department"],
                name="uq_department_supervisor_employee_department",
            ),
        ]

    def __str__(self):
        return f"{self.employee_id} supervisa {self.department_id}"
