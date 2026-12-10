from django.core.validators import MinLengthValidator
from django.db import models
from django.db.models.functions import Lower

class Position(models.Model):
    name = models.CharField('Nombre', max_length=90, validators=[MinLengthValidator(2)])
    description = models.CharField('Descripción', max_length=240, blank=True)
    is_active = models.BooleanField('Activo', default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Puesto'
        verbose_name_plural = 'Puestos'
        ordering = ['name']
        constraints = [models.UniqueConstraint(Lower('name'), name='positions_name_ci_unique')]

    def __str__(self):
        return self.name
