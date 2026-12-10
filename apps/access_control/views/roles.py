from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from apps.access_control.forms import RoleCreateForm, RolePermissionsForm, UserRolesForm
from apps.access_control.services import (
    create_role,
    sync_default_roles,
    update_role_permissions,
    update_user_roles,
)
from apps.identity.models import User


def _require_superuser(user) -> None:
    if not user.is_active or not user.is_superuser:
        raise PermissionDenied


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def roles_list(request):
    _require_superuser(request.user)
    create_form = RoleCreateForm()
    user_form = UserRolesForm()
    status_code = 200

    if request.method == "POST":
        create_form = RoleCreateForm(request.POST)
        if create_form.is_valid():
            role = create_role(
                create_form.cleaned_data["name"],
                create_form.cleaned_data["permissions"],
                actor=request.user,
            )
            messages.success(request, f"Rol creado: {role.name}.")
            return redirect("access_control:roles")
        status_code = 400

    roles = (
        Group.objects.annotate(user_count=Count("user", distinct=True))
        .prefetch_related("permissions", "permissions__content_type")
        .order_by("name")
    )
    users = User.objects.filter(is_active=True).prefetch_related("groups").order_by("email")[:50]

    return render(
        request,
        "access_control/roles.html",
        {
            "roles": roles,
            "users": users,
            "create_form": create_form,
            "user_form": user_form,
        },
        status=status_code,
    )


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def role_edit(request, pk: int):
    _require_superuser(request.user)
    role = get_object_or_404(Group, pk=pk)
    if request.method == "POST":
        form = RolePermissionsForm(request.POST)
        if form.is_valid():
            update_role_permissions(role, form.cleaned_data["permissions"], actor=request.user)
            messages.success(request, f"Permisos actualizados para el rol {role.name}.")
            return redirect("access_control:roles")
        status_code = 400
    else:
        form = RolePermissionsForm(initial={"permissions": role.permissions.all()})
        status_code = 200

    return render(
        request,
        "access_control/role_edit.html",
        {"role": role, "form": form},
        status=status_code,
    )


@never_cache
@login_required
@require_POST
def assign_user_roles(request):
    _require_superuser(request.user)
    form = UserRolesForm(request.POST)
    if form.is_valid():
        target = update_user_roles(
            form.cleaned_data["user"],
            form.cleaned_data["groups"],
            actor=request.user,
        )
        messages.success(request, f"Roles actualizados para {target.email}.")
        return redirect("access_control:roles")

    roles = (
        Group.objects.annotate(user_count=Count("user", distinct=True))
        .prefetch_related("permissions", "permissions__content_type")
        .order_by("name")
    )
    users = User.objects.filter(is_active=True).prefetch_related("groups").order_by("email")[:50]
    return render(
        request,
        "access_control/roles.html",
        {
            "roles": roles,
            "users": users,
            "create_form": RoleCreateForm(),
            "user_form": form,
        },
        status=400,
    )


@never_cache
@login_required
@require_POST
def sync_roles(request):
    _require_superuser(request.user)
    count = sync_default_roles(actor=request.user)
    messages.success(request, f"Roles base sincronizados ({count}).")
    return redirect("access_control:roles")
