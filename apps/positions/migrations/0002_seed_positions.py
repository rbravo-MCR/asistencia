from django.db import migrations

NAMES = ('Director', 'Subdirector', 'Líder', 'Agente', 'Desarrollador', 'Diseñador')

def seed(apps, schema_editor):
    Position = apps.get_model('positions', 'Position')
    for name in NAMES:
        Position.objects.using(schema_editor.connection.alias).get_or_create(name=name)

class Migration(migrations.Migration):
    dependencies = [('positions', '0001_initial')]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
