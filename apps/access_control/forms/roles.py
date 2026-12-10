from django import forms
from django.contrib.auth.models import Group

from apps.access_control.services.roles import manageable_permissions
from apps.identity.models import User


class PermissionChoiceField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj) -> str:
        return f"{obj.content_type.app_label}.{obj.codename} — {obj.name}"


class RoleCreateForm(forms.Form):
    name = forms.CharField(label="Nombre del rol", max_length=150)
    permissions = PermissionChoiceField(
        label="Permisos",
        queryset=manageable_permissions(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    def clean_name(self) -> str:
        name = self.cleaned_data["name"].strip()
        if not name:
            raise forms.ValidationError("Indica el nombre del rol.")
        if Group.objects.filter(name__iexact=name).exists():
            raise forms.ValidationError("Ya existe un rol con ese nombre.")
        return name


class RolePermissionsForm(forms.Form):
    permissions = PermissionChoiceField(
        label="Permisos asignados",
        queryset=manageable_permissions(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )


class UserRolesForm(forms.Form):
    user = forms.ModelChoiceField(
        label="Usuario",
        queryset=User.objects.filter(is_active=True).order_by("email"),
    )
    groups = forms.ModelMultipleChoiceField(
        label="Roles",
        queryset=Group.objects.order_by("name"),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )
