from typing import ClassVar

from django import forms

from apps.attendance.models import WorkCenter
from apps.core.models import OperationalPolicy
from apps.employees.models import Employee
from apps.leaves.models import Holiday


class OperationalPolicyForm(forms.ModelForm):
    class Meta:
        model = OperationalPolicy
        fields = (
            "ordinary_onsite_start",
            "ordinary_onsite_end",
            "administrative_absence_cutoff",
            "pin_max_attempts",
            "pin_lock_minutes",
            "default_center_radius_m",
            "default_center_max_accuracy_m",
        )
        widgets: ClassVar = {
            "ordinary_onsite_start": forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
            "ordinary_onsite_end": forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
            "administrative_absence_cutoff": forms.TimeInput(
                format="%H:%M", attrs={"type": "time"}
            ),
        }

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("ordinary_onsite_start")
        end = cleaned.get("ordinary_onsite_end")
        cutoff = cleaned.get("administrative_absence_cutoff")
        if start and end and end <= start:
            self.add_error(
                "ordinary_onsite_end",
                "La salida ordinaria debe ser posterior a la entrada.",
            )
        if start and cutoff and cutoff < start:
            self.add_error(
                "administrative_absence_cutoff",
                "El corte administrativo no puede ser anterior a la entrada ordinaria.",
            )
        for field_name in (
            "pin_max_attempts",
            "pin_lock_minutes",
            "default_center_radius_m",
            "default_center_max_accuracy_m",
        ):
            value = cleaned.get(field_name)
            if value is not None and value < 1:
                self.add_error(field_name, "El valor debe ser mayor que cero.")
        return cleaned


class HolidayForm(forms.ModelForm):
    class Meta:
        model = Holiday
        fields = ("date", "name")
        widgets: ClassVar = {
            "date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }


class WorkCenterForm(forms.ModelForm):
    class Meta:
        model = WorkCenter
        fields = ("name", "latitude", "longitude", "radius_m", "max_accuracy_m")

    def clean(self):
        cleaned = super().clean()
        lat = cleaned.get("latitude")
        lon = cleaned.get("longitude")
        if lat is not None and not (-90 <= lat <= 90):
            self.add_error("latitude", "La latitud debe estar entre -90 y 90.")
        if lon is not None and not (-180 <= lon <= 180):
            self.add_error("longitude", "La longitud debe estar entre -180 y 180.")
        if cleaned.get("radius_m") is not None and cleaned["radius_m"] < 1:
            self.add_error("radius_m", "El radio debe ser mayor que cero.")
        if cleaned.get("max_accuracy_m") is not None and cleaned["max_accuracy_m"] < 1:
            self.add_error("max_accuracy_m", "La precisión máxima debe ser mayor que cero.")
        return cleaned


class WorkCenterEmployeesForm(forms.Form):
    employees = forms.ModelMultipleChoiceField(
        label="Empleados autorizados para marcaje presencial",
        queryset=Employee.objects.filter(is_active=True, requires_attendance=True).select_related(
            "department"
        ),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )
