import logging

from django.contrib.auth.models import Group, Permission
from django.db import transaction

from apps.access_control.management.commands.seed_roles import (
    ROLE_PERMISSIONS,
    synchronize_role,
)

logger = logging.getLogger(__name__)

MANAGED_APP_LABELS = (
    "employees",
    "departments",
    "positions",
    "planning",
    "attendance",
    "leaves",
)


def manageable_permissions():
    """Permisos de dominio administrables desde el portal."""
    return (
        Permission.objects.filter(content_type__app_label__in=MANAGED_APP_LABELS)
        .select_related("content_type")
        .order_by("content_type__app_label", "codename")
    )


@transaction.atomic
def create_role(name: str, permissions, *, actor) -> Group:
    clean_name = name.strip()
    group = Group.objects.create(name=clean_name)
    group.permissions.set(permissions)
    logger.info(
        "role_created role=%s perms=%s actor=%s",
        group.name,
        len(permissions),
        actor.pk,
    )
    return group


@transaction.atomic
def update_role_permissions(group: Group, permissions, *, actor) -> Group:
    group.permissions.set(permissions)
    logger.info(
        "role_permissions_updated role=%s perms=%s actor=%s",
        group.name,
        len(permissions),
        actor.pk,
    )
    return group


@transaction.atomic
def update_user_roles(target_user, groups, *, actor):
    target_user.groups.set(groups)
    logger.info(
        "user_roles_updated user=%s roles=%s actor=%s",
        target_user.pk,
        [g.name for g in groups],
        actor.pk,
    )
    return target_user


@transaction.atomic
def sync_default_roles(*, actor) -> int:
    for role_name, permission_specs in ROLE_PERMISSIONS.items():
        synchronize_role(role_name, permission_specs)
    logger.info("default_roles_synchronized count=%s actor=%s", len(ROLE_PERMISSIONS), actor.pk)
    return len(ROLE_PERMISSIONS)
