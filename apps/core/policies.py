from dataclasses import dataclass
from datetime import time

from django.conf import settings
from django.db.utils import OperationalError, ProgrammingError

DEFAULT_ONSITE_START = time(8, 0)
DEFAULT_ONSITE_END = time(17, 0)
DEFAULT_ADMINISTRATIVE_CUTOFF = time(8, 30)
DEFAULT_CENTER_RADIUS_M = 10
DEFAULT_CENTER_MAX_ACCURACY_M = 10


@dataclass(frozen=True)
class OperationalPolicySnapshot:
    ordinary_onsite_start: time
    ordinary_onsite_end: time
    administrative_absence_cutoff: time
    pin_max_attempts: int
    pin_lock_minutes: int
    default_center_radius_m: int
    default_center_max_accuracy_m: int


def default_operational_policy() -> OperationalPolicySnapshot:
    return OperationalPolicySnapshot(
        ordinary_onsite_start=DEFAULT_ONSITE_START,
        ordinary_onsite_end=DEFAULT_ONSITE_END,
        administrative_absence_cutoff=DEFAULT_ADMINISTRATIVE_CUTOFF,
        pin_max_attempts=getattr(settings, "ATTENDANCE_PIN_MAX_ATTEMPTS", 5),
        pin_lock_minutes=getattr(settings, "ATTENDANCE_PIN_LOCK_MINUTES", 15),
        default_center_radius_m=DEFAULT_CENTER_RADIUS_M,
        default_center_max_accuracy_m=DEFAULT_CENTER_MAX_ACCURACY_M,
    )


def get_operational_policy() -> OperationalPolicySnapshot:
    """Devuelve la política operativa vigente desde DB o los valores por defecto."""
    from .models import OperationalPolicy

    try:
        record = OperationalPolicy.objects.filter(pk=1).first()
    except (OperationalError, ProgrammingError):
        return default_operational_policy()

    if record is None:
        return default_operational_policy()

    return OperationalPolicySnapshot(
        ordinary_onsite_start=record.ordinary_onsite_start,
        ordinary_onsite_end=record.ordinary_onsite_end,
        administrative_absence_cutoff=record.administrative_absence_cutoff,
        pin_max_attempts=record.pin_max_attempts,
        pin_lock_minutes=record.pin_lock_minutes,
        default_center_radius_m=record.default_center_radius_m,
        default_center_max_accuracy_m=record.default_center_max_accuracy_m,
    )
