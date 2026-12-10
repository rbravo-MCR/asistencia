from django.db import migrations, models
import django.core.validators
from django.db.models.functions import Lower

class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [
        migrations.CreateModel(
            name='Position',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=90, verbose_name='Nombre', validators=[django.core.validators.MinLengthValidator(2)])),
                ('description', models.CharField(blank=True, max_length=240, verbose_name='Descripción')),
                ('is_active', models.BooleanField(db_index=True, default=True, verbose_name='Activo')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={'verbose_name': 'Puesto', 'verbose_name_plural': 'Puestos', 'ordering': ['name']},
        ),
        migrations.AddConstraint(model_name='position', constraint=models.UniqueConstraint(Lower('name'), name='positions_name_ci_unique')),
    ]
