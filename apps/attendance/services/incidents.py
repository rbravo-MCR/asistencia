from dataclasses import dataclass
from datetime import date, datetime, timedelta

from django.utils import timezone

from apps.attendance.models import IncidentKind, Punch
from apps.core.policies import DEFAULT_ADMINISTRATIVE_CUTOFF, get_operational_policy
from apps.employees.models import Employee
from apps.employees.models.categories import EmploymentCategory
from apps.planning.domain.modality import MODALITY_LABELS, WorkModality
from apps.planning.models import ShiftAssignment, ShiftSlot

ADMINISTRATIVE_ABSENCE_CUTOFF = DEFAULT_ADMINISTRATIVE_CUTOFF


@dataclass(frozen=True)
class DetectedIncident:
    employee: Employee
    date: date
    kind: IncidentKind
    slot: ShiftSlot
    modality: str
    on_call: bool
    entry: Punch | None

    def get_kind_display(self):
        return self.kind.label

    def get_modality_display(self):
        return MODALITY_LABELS[self.modality]


def detect_incidents(employees, start, end, now):
    tz = timezone.get_default_timezone()
    policy = get_operational_policy()
    assignments = {
        (assignment.employee_id, assignment.date): assignment
        for assignment in ShiftAssignment.objects.filter(
            employee__in=employees,
            employee__requires_attendance=True,
            slot__isnull=False,
            date__range=(start, end),
        ).select_related("employee", "slot")
    }
    entries = {}
    exits = set()
    for punch in Punch.objects.filter(
        employee__in=employees,
        date__range=(start, end),
        occurred_at__lte=now,
    ).select_related("employee", "slot"):
        key = (punch.employee_id, punch.date)
        if punch.kind == Punch.Kind.IN:
            entries[key] = punch
        else:
            exits.add(key)
    assignments.update(entries)

    for key, shift in assignments.items():
        entry = entries.get(key)
        start_at = datetime.combine(shift.date, shift.slot.start, tz)
        end_day = shift.date + timedelta(days=int(shift.slot.overnight))
        end_at = datetime.combine(end_day, shift.slot.end, tz)
        kinds = []
        if not entry and now > end_at:
            kinds.append(IncidentKind.ABSENCE)
        if entry and entry.occurred_at > start_at:
            cutoff_applies = (
                shift.employee.category == EmploymentCategory.ADMINISTRATIVE
                and shift.modality == WorkModality.ONSITE
                and not shift.on_call
                and shift.slot.start == policy.ordinary_onsite_start
                and entry.occurred_at
                >= datetime.combine(shift.date, policy.administrative_absence_cutoff, tz)
            )
            kinds.append(IncidentKind.ABSENCE if cutoff_applies else IncidentKind.LATE)
        if entry and key not in exits and now > end_at:
            kinds.append(IncidentKind.MISSING_EXIT)
        for kind in kinds:
            yield DetectedIncident(
                shift.employee, shift.date, kind, shift.slot, shift.modality, shift.on_call, entry
            )
