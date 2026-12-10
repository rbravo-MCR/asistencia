from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

ROLE_PERMISSIONS = {
    "Recursos Humanos": (
        ("employees", "view_employee"),
        ("employees", "add_employee"),
        ("employees", "change_employee"),
        ("departments", "view_department"),
        ("leaves", "manage_hr_leaves"),
    ),
    "Director": (
        ("leaves", "director_approve_leaverequest"),
    ),
    "Jefe de departamento": (),
    "Empleado": (),
}


def resolve_permissions(permission_specs):
    """Resuelve los permisos requeridos para un rol."""

    permissions = []

    for app_label, codename in permission_specs:
        try:
            permission = Permission.objects.get(
                content_type__app_label=app_label,
                codename=codename,
            )
        except Permission.DoesNotExist as exc:
            raise CommandError(f"Permiso inexistente: {app_label}.{codename}") from exc

        permissions.append(permission)

    return permissions


def synchronize_role(name, permission_specs):
    """Crea un grupo o sincroniza sus permisos."""

    permissions = resolve_permissions(permission_specs)

    group, created = Group.objects.get_or_create(name=name)

    group.permissions.set(permissions)

    return created


class Command(BaseCommand):
    help = "Inicializa los roles del sistema MCR"

    @transaction.atomic
    def handle(self, *args, **options):
        for name, permission_specs in ROLE_PERMISSIONS.items():
            created = synchronize_role(
                name,
                permission_specs,
            )

            action = "CREADO" if created else "ACTUALIZADO"

            self.stdout.write(self.style.SUCCESS(f"{action}: {name}"))
