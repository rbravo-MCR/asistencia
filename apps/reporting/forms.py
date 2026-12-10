from datetime import timedelta

from django import forms

from apps.departments.models import Department


class ReportFilterForm(forms.Form):
    start = forms.DateField(
        label="Desde",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )
    end = forms.DateField(
        label="Hasta",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )
    department = forms.ModelChoiceField(
        label="Departamento",
        queryset=Department.objects.none(),
        required=False,
        empty_label="Todos los departamentos",
    )

    def __init__(self, *args, departments=None, **kwargs):
        super().__init__(*args, **kwargs)
        if departments is not None:
            self.fields["department"].queryset = departments

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start")
        end = cleaned.get("end")
        if start and end:
            if end < start:
                self.add_error("end", "La fecha final debe ser igual o posterior a la inicial.")
            elif end - start > timedelta(days=92):
                raise forms.ValidationError(
                    "Selecciona un periodo máximo de 93 días por reporte."
                )
        return cleaned
