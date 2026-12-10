from django import forms

from apps.employees.models import Employee
from apps.leaves.domain.workflow import PERMIT_TYPE_LABELS, DecisionChoice
from apps.leaves.models import BalanceMovement


class DateRangeRequestForm(forms.Form):
    start_date = forms.DateField(
        label="Fecha de inicio",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )
    end_date = forms.DateField(
        label="Fecha de término",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )
    reason = forms.CharField(
        label="Motivo",
        max_length=1000,
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_date")
        end = cleaned.get("end_date")
        if start and end and end < start:
            self.add_error(
                "end_date",
                "La fecha de término debe ser igual o posterior a la de inicio.",
            )
        return cleaned


class VacationRequestForm(DateRangeRequestForm):
    pass


class PermitRequestForm(DateRangeRequestForm):
    permit_type = forms.ChoiceField(
        label="Tipo de permiso",
        choices=list(PERMIT_TYPE_LABELS.items()),
    )
    field_order = ("permit_type", "start_date", "end_date", "reason")


class DecisionForm(forms.Form):
    decision = forms.ChoiceField(label="Decisión", choices=())
    note = forms.CharField(
        label="Comentario",
        max_length=1000,
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, approve_label: str = "Autorizar", **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["decision"].choices = (
            (DecisionChoice.APPROVE, approve_label),
            (DecisionChoice.REJECT, "Rechazar"),
        )

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("decision") == DecisionChoice.REJECT and not (
            cleaned.get("note") or ""
        ).strip():
            self.add_error("note", "Indica el motivo del rechazo.")
        return cleaned


class CancelRequestForm(forms.Form):
    reason = forms.CharField(
        label="Motivo de cancelación",
        max_length=1000,
        widget=forms.Textarea(attrs={"rows": 3}),
    )


class BalanceAdjustmentForm(forms.Form):
    employee = forms.ModelChoiceField(
        label="Empleado",
        queryset=Employee.objects.filter(is_active=True).select_related("department"),
    )
    kind = forms.ChoiceField(
        label="Tipo de movimiento",
        choices=(
            (BalanceMovement.Kind.GRANT, BalanceMovement.Kind.GRANT.label),
            (BalanceMovement.Kind.ADJUSTMENT, BalanceMovement.Kind.ADJUSTMENT.label),
        ),
    )
    delta_days = forms.IntegerField(
        label="Días",
        help_text="Usa un número positivo para sumar días o negativo para descontar en un ajuste.",
    )
    note = forms.CharField(
        label="Motivo o respaldo",
        max_length=500,
        widget=forms.Textarea(attrs={"rows": 2}),
    )

    def clean(self):
        cleaned = super().clean()
        delta = cleaned.get("delta_days")
        kind = cleaned.get("kind")
        if delta == 0:
            self.add_error("delta_days", "Indica una cantidad distinta de cero.")
        elif kind == BalanceMovement.Kind.GRANT and delta is not None and delta < 0:
            self.add_error("delta_days", "Una asignación de días debe ser positiva.")
        return cleaned
