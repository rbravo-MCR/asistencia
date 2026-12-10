from django import forms

from apps.attendance.models import Punch, WorkCenter


class PunchForm(forms.Form):
    date = forms.DateField(widget=forms.HiddenInput(), input_formats=["%Y-%m-%d"])
    kind = forms.ChoiceField(choices=Punch.Kind.choices)
    pin = forms.RegexField(
        label="PIN de asistencia",
        regex=r"\A[0-9]{4}\Z",
        max_length=4,
        strip=False,
        error_messages={"invalid": "Escribe los cuatro dígitos de tu PIN."},
        widget=forms.PasswordInput(
            attrs={"inputmode": "numeric", "autocomplete": "off", "pattern": "[0-9]{4}"}
        ),
    )
    center = forms.ModelChoiceField(
        label="Centro de trabajo", queryset=WorkCenter.objects.none(), required=False
    )
    latitude = forms.FloatField(
        min_value=-90, max_value=90, required=False, widget=forms.HiddenInput()
    )
    longitude = forms.FloatField(
        min_value=-180, max_value=180, required=False, widget=forms.HiddenInput()
    )
    accuracy = forms.FloatField(min_value=0, required=False, widget=forms.HiddenInput())

    def __init__(self, *args, centers, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["center"].queryset = centers
