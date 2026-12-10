from django.db import models


class EmploymentCategory(models.TextChoices):
    ADMINISTRATIVE = "ADMINISTRATIVE", "Administrativo"
    OPERATIONAL = "OPERATIONAL", "Operativo"
