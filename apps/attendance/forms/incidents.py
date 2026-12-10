from datetime import timedelta

from django import forms

from apps.attendance.models import Justification


class IncidentPeriod(forms.Form):
    start = forms.DateField(
        label="Desde", widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})
    )
    end = forms.DateField(
        label="Hasta", widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})
    )

    def clean(self):
        values = super().clean()
        start = values.get("start")
        end = values.get("end")
        if start and end and not timedelta(0) <= end - start <= timedelta(days=30):
            raise forms.ValidationError(
                "Selecciona un periodo de hasta 31 días en orden cronológico."
            )
        return values


class JustifyForm(forms.Form):
    reason = forms.CharField(
        label="Motivo", max_length=1000, widget=forms.Textarea(attrs={"rows": 4})
    )


class ReviewForm(forms.Form):
    decision = forms.ChoiceField(
        label="Decisión",
        choices=(
            (Justification.Decision.APPROVED, "Justificar"),
            (Justification.Decision.REJECTED, "Rechazar"),
        ),
    )
    note = forms.CharField(
        label="Comentario",
        max_length=1000,
        required=False,
        widget=forms.Textarea(attrs={"rows": 4}),
    )

    def clean(self):
        values = super().clean()
        if values.get("decision") == Justification.Decision.REJECTED and not values.get("note"):
            self.add_error("note", "Indica el motivo del rechazo.")
        return values
