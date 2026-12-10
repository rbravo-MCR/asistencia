from datetime import date, time, timedelta

from django.db.models import F

from apps.core.policies import DEFAULT_ONSITE_END, DEFAULT_ONSITE_START, get_operational_policy

from .domain.modality import WorkModality
from .models import ShiftAssignment, ShiftSlot

ONSITE_START = DEFAULT_ONSITE_START
ONSITE_END = DEFAULT_ONSITE_END


def ordinary_onsite_window() -> tuple[time, time]:
    policy = get_operational_policy()
    return policy.ordinary_onsite_start, policy.ordinary_onsite_end


def standard_slot(day):
    start, end = ordinary_onsite_window()
    return ShiftSlot(label="Presencial", date=day, start=start, end=end)


def persist_standard_slot(slot):
    start, end = ordinary_onsite_window()
    existing = ShiftSlot.objects.filter(date=slot.date, start=start, end=end).first()
    if existing:
        return existing
    return ShiftSlot.objects.get_or_create(
        date=slot.date, label="Presencial", start=start, end=end
    )[0]


def ordinary_schedule_error(day, modality, on_call, slot=None):
    if modality != WorkModality.ONSITE or on_call:
        return None
    if day.weekday() >= 5:
        return "El turno presencial ordinario es de lunes a viernes."
    start, end = ordinary_onsite_window()
    if slot and (slot.start, slot.end) != (start, end):
        return f"El turno presencial ordinario es de {start:%H:%M} a {end:%H:%M}."
    return None


def overlaps_adjacent_day(employee, slot):
    # With one assignment per date, only the previous and following nights can overlap.
    adjacent = ShiftAssignment.objects.filter(employee=employee, slot__isnull=False)
    if (
        slot.date > date.min
        and adjacent.filter(
            date=slot.date - timedelta(days=1),
            slot__end__lt=F("slot__start"),
            slot__end__gt=slot.start,
        ).exists()
    ):
        return True
    return (
        slot.overnight
        and adjacent.filter(
            date=slot.date + timedelta(days=1),
            slot__start__lt=slot.end,
        ).exists()
    )
