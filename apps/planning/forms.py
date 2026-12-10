from django import forms

from .domain.modality import (
    MODALITY_LABELS,
    ModalityError,
    WorkModality,
    allowed_modalities,
    validate_assignment,
)
from .models import ShiftSlot
from .scheduling import ordinary_schedule_error, overlaps_adjacent_day, standard_slot


class DayForm(forms.Form):
    slot = forms.ModelChoiceField(
        label="Horario",
        queryset=ShiftSlot.objects.none(),
        required=False,
        empty_label="Sin horario",
    )
    modality = forms.ChoiceField(label="Modalidad", required=False)
    on_call = forms.BooleanField(label="Guardia", required=False)

    def __init__(self, *args, employee, day, **kwargs):
        super().__init__(*args, **kwargs)
        self.day = day
        self.employee = employee
        self.department_name = employee.department.name
        self.fields["slot"].queryset = ShiftSlot.objects.filter(date=day)
        modes = allowed_modalities(self.department_name)
        self.can_guard = WorkModality.HOME_OFFICE in modes
        self.fields["modality"].choices = [
            ("", "Sin turno"),
            *((mode.value, MODALITY_LABELS[mode]) for mode in modes),
        ]

    def clean(self):
        data = super().clean()
        if "modality" not in self.data:
            raise forms.ValidationError("Selecciona la modalidad o Sin turno.")
        if "modality" not in data:
            return data
        mode = data["modality"]
        if data["on_call"] and not mode:
            mode = data["modality"] = WorkModality.HOME_OFFICE
        slot = data.get("slot")
        error = ordinary_schedule_error(self.day, mode, data["on_call"], slot)
        if error:
            self.add_error("modality", error)
        elif mode == WorkModality.ONSITE and not data["on_call"] and slot is None:
            slot = data["slot"] = standard_slot(self.day)
        if slot and not mode:
            self.add_error("modality", "Selecciona una modalidad para este horario.")
        if slot and overlaps_adjacent_day(self.employee, slot):
            self.add_error("slot", "Este horario se cruza con otro turno del empleado.")
        if mode:
            try:
                validate_assignment(self.department_name, mode, data["on_call"])
            except ModalityError as exc:
                raise forms.ValidationError(str(exc)) from exc
        return data
