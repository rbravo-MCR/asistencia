from .domain.modality import MODALITY_LABELS
from .models import ShiftChange


def shift_snapshot(assignment):
    if assignment is None:
        return None
    slot = assignment.slot
    return {
        "modality": MODALITY_LABELS[assignment.modality],
        "on_call": assignment.on_call,
        "schedule": str(slot) if slot else None,
        "slot_id": assignment.slot_id,
    }


def record_shift_change(employee, actor, day, before, assignment):
    after = shift_snapshot(assignment)
    if before != after:
        ShiftChange.objects.create(
            employee=employee, actor=actor, date=day, before=before, after=after
        )
