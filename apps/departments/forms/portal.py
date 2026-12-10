from django import forms
from django.core.exceptions import ValidationError

from apps.departments.models import Department, DepartmentSupervisor


class StyledModelForm(forms.ModelForm):
    """Aplica presentación sin alterar la definición de campos del modelo."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "mcr-input")


class DepartmentForm(StyledModelForm):
    is_active = forms.NullBooleanField(label="Estado", required=False, initial=True)

    class Meta:
        model = Department
        fields = ("name", "is_active")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["is_active"].widget.choices = [
            ("unknown", "Sin clasificar"),
            ("true", "Activo"),
            ("false", "Inactivo"),
        ]


class DepartmentSupervisorForm(StyledModelForm):
    class Meta:
        model = DepartmentSupervisor
        fields = "__all__"

    def __init__(self, *args, department=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.department = department
        for name in ("assigned_by", "assigned_at", "created_at", "updated_at"):
            self.fields.pop(name, None)
        self.fields.pop("department", None)
        employee_field = self.fields.get("employee")
        if employee_field is not None:
            queryset = employee_field.queryset
            if hasattr(queryset.model, "is_active"):
                queryset = queryset.filter(is_active=True)
            if department is not None:
                queryset = queryset.filter(department=department)
            employee_field.queryset = queryset

    def save(self, commit=True):
        obj = super().save(commit=False)
        if self.department is None:
            raise ValidationError("Se requiere un departamento.")
        obj.department = self.department
        if commit:
            obj.full_clean()
            obj.save()
            self.save_m2m()
        return obj
