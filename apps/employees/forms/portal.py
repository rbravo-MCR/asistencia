import re
from typing import ClassVar

from django import forms
from django.db.models import Q
from django.utils import timezone

from apps.employees.models import Employee
from apps.identity.models import User


class EmployeeForm(forms.ModelForm):
    email = forms.EmailField(label="Correo electrónico", max_length=254)

    class Meta:
        model = Employee
        fields = (
            "first_name",
            "last_name",
            "birth_date",
            "address",
            "email",
            "mobile",
            "rfc",
            "nss",
            "hired_at",
            "department",
            "position",
            "manager",
            "category",
            "bank",
            "clabe",
        )
        labels: ClassVar = {
            "first_name": "Nombre(s)",
            "last_name": "Apellidos",
            "hired_at": "Fecha de ingreso a la empresa",
            "department": "Departamento",
            "category": "Categoría laboral",
        }
        widgets: ClassVar = {
            "birth_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "hired_at": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "mobile": forms.TextInput(attrs={"type": "tel"}),
            "nss": forms.TextInput(attrs={"inputmode": "numeric"}),
            "clabe": forms.TextInput(attrs={"inputmode": "numeric"}),
        }
        help_texts: ClassVar = {
            "manager": "Déjalo vacío si no tiene jefe inmediato.",
            "nss": "11 dígitos, incluidos los ceros iniciales.",
            "clabe": "18 dígitos.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        employee = self.instance
        if not employee._state.adding:
            self.initial["email"] = employee.user.email
        for name in ("birth_date", "address", "rfc", "mobile", "nss", "clabe", "bank", "position"):
            self.fields[name].required = employee._state.adding or bool(getattr(employee, name))
        for name in ("position", "department", "manager"):
            field = self.fields[name]
            active = ~Q(is_active=False) if name == "department" else Q(is_active=True)
            field.queryset = field.queryset.filter(active | Q(pk=getattr(employee, f"{name}_id")))
        self.fields["manager"].queryset = self.fields["manager"].queryset.exclude(pk=employee.pk)
        for field in self.fields.values():
            field.widget.attrs["class"] = "mcr-input"

    def sections(self):
        groups = (
            (
                "Datos personales",
                (
                    "first_name",
                    "last_name",
                    "birth_date",
                    "address",
                    "email",
                    "mobile",
                    "rfc",
                    "nss",
                ),
            ),
            ("Datos laborales", ("hired_at", "department", "position", "manager", "category")),
            ("Datos bancarios", ("bank", "clabe")),
        )
        for title, names in groups:
            fields = [self[name] for name in names if name in self.fields]
            if fields:
                yield title, fields

    def clean_email(self):
        email = User.objects.normalize_identifier(self.cleaned_data["email"])
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.user_id).exists():
            raise forms.ValidationError("Ya existe un usuario con este correo.")
        return email

    def clean_rfc(self):
        rfc = self.cleaned_data["rfc"].upper()
        if rfc and not re.fullmatch(r"[A-ZÑ&]{4}[0-9]{6}[A-Z0-9]{3}", rfc):
            raise forms.ValidationError(
                "Ingresa el RFC de persona física con homoclave (13 caracteres)."
            )
        return rfc

    def clean_mobile(self):
        mobile = re.sub(r"[\s()-]", "", self.cleaned_data["mobile"])
        if mobile and not re.fullmatch(r"(?:[0-9]{10}|\+[1-9][0-9]{7,14})", mobile):
            raise forms.ValidationError(
                "Ingresa 10 dígitos o incluye el prefijo internacional con +."
            )
        return mobile

    def clean_nss(self):
        nss = self.cleaned_data["nss"]
        if nss and not re.fullmatch(r"[0-9]{11}", nss):
            raise forms.ValidationError("Ingresa los 11 dígitos del IMSS.")
        return nss

    def clean_clabe(self):
        clabe = self.cleaned_data["clabe"]
        if not clabe:
            return clabe
        if not re.fullmatch(r"[0-9]{18}", clabe):
            raise forms.ValidationError("Ingresa los 18 dígitos de la CLABE.")
        weights = (3, 7, 1)
        total = sum(int(digit) * weights[i % 3] for i, digit in enumerate(clabe[:-1]))
        if int(clabe[-1]) != -total % 10:
            raise forms.ValidationError("Revisa la CLABE. El dígito verificador no coincide.")
        return clabe

    def clean_manager(self):
        manager = self.cleaned_data["manager"]
        ancestor = manager
        seen = {self.instance.pk}
        while ancestor is not None:
            if ancestor.pk in seen:
                raise forms.ValidationError(
                    "La asignación formaría un ciclo entre jefes y empleados."
                )
            seen.add(ancestor.pk)
            ancestor = ancestor.manager
        return manager

    def clean(self):
        cleaned = super().clean()
        birth_date = cleaned.get("birth_date")
        hired_at = cleaned.get("hired_at")
        if birth_date and birth_date > timezone.localdate():
            self.add_error("birth_date", "La fecha de nacimiento no puede ser futura.")
        if birth_date and hired_at and hired_at <= birth_date:
            self.add_error("hired_at", "El ingreso debe ser posterior al nacimiento.")
        for field, label in (("rfc", "RFC"), ("nss", "número del IMSS")):
            value = cleaned.get(field)
            if (
                value
                and Employee.objects.filter(**{field: value}).exclude(pk=self.instance.pk).exists()
            ):
                self.add_error(field, f"Ya existe un empleado con este {label}.")
        return cleaned
