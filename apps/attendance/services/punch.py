from datetime import timedelta
from math import asin, cos, radians, sin, sqrt

from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.attendance.models import Punch, WorkCenter
from apps.attendance_credentials.models import AttendanceCredential
from apps.attendance_credentials.services.hash_pin import verify_pin_hash
from apps.core.policies import get_operational_policy
from apps.planning.domain.modality import WorkModality
from apps.planning.models import ShiftAssignment


def current_shifts(employee, now):
    local_now = timezone.localtime(now)
    today = local_now.date()
    yesterday = today - timedelta(days=1)
    entries = {
        entry.date: entry
        for entry in Punch.objects.filter(
            employee=employee, date__in=(today, yesterday), kind=Punch.Kind.IN
        ).select_related("slot")
    }
    shifts = {
        assignment.date: assignment
        for assignment in ShiftAssignment.objects.filter(
            employee=employee, date__in=(today, yesterday), slot__isnull=False
        ).select_related("slot")
    }
    shifts.update(entries)
    previous = shifts.get(yesterday)
    if previous and (
        not previous.slot.overnight
        or (yesterday not in entries and local_now.time() > previous.slot.end)
    ):
        del shifts[yesterday]
    return shifts


def verify_credential(employee, pin, now):
    credential = (
        AttendanceCredential.objects.select_for_update()
        .filter(employee=employee, is_active=True)
        .first()
    )
    if credential is None:
        raise ValidationError("Tu credencial de asistencia no está activa.")
    if credential.locked_until and credential.locked_until > now:
        raise ValidationError("PIN bloqueado temporalmente. Inténtalo de nuevo más tarde.")
    fields = ("failed_attempts", "locked_until", "updated_at")
    if verify_pin_hash(pin, credential.pin_hash):
        if credential.failed_attempts or credential.locked_until:
            credential.failed_attempts = 0
            credential.locked_until = None
            credential.save(update_fields=fields)
        return

    credential.failed_attempts = 1 if credential.locked_until else credential.failed_attempts + 1
    credential.locked_until = None
    policy = get_operational_policy()
    if credential.failed_attempts >= policy.pin_max_attempts:
        credential.locked_until = now + timedelta(minutes=policy.pin_lock_minutes)
    credential.save(update_fields=fields)
    raise ValidationError("El PIN de asistencia es incorrecto.")


def onsite_evidence(employee, center, latitude, longitude, accuracy):
    if center is not None:
        center = (
            WorkCenter.objects.select_for_update(of=("self",))
            .filter(pk=center.pk, employees=employee, is_active=True)
            .first()
        )
    if center is None:
        raise ValidationError("Selecciona un centro de trabajo autorizado.")
    if latitude is None or longitude is None or accuracy is None:
        raise ValidationError("Comparte tu ubicación para registrar el marcaje presencial.")
    if not 0 < accuracy <= center.max_accuracy_m:
        raise ValidationError("La ubicación no tiene la precisión requerida. Vuelve a intentarlo.")
    center_lat = radians(center.latitude)
    actual_lat = radians(latitude)
    arc = sin((actual_lat - center_lat) / 2) ** 2 + (
        cos(center_lat) * cos(actual_lat) * sin(radians(longitude - center.longitude) / 2) ** 2
    )
    distance = 2 * 6_371_000 * asin(sqrt(min(1, arc)))
    if distance > center.radius_m:
        raise ValidationError("Tu ubicación está fuera del centro de trabajo seleccionado.")
    return {"center": center, "distance_m": distance, "accuracy_m": accuracy}


def register_punch(employee, data, now):
    """Record one punch while the caller holds the employee row lock."""
    verify_credential(employee, data["pin"], now)
    day = data["date"]
    kind = data["kind"]
    shift = current_shifts(employee, now).get(day)
    if shift is None:
        raise ValidationError("No hay un turno con horario disponible para esa jornada.")
    punches = Punch.objects.filter(employee=employee, date=day)
    if punches.filter(kind=kind).exists():
        return False
    if kind == Punch.Kind.OUT and (not isinstance(shift, Punch) or now <= shift.occurred_at):
        raise ValidationError("Registra la entrada antes de registrar la salida.")
    evidence = {}
    if shift.modality == WorkModality.ONSITE:
        evidence = onsite_evidence(
            employee, data["center"], data["latitude"], data["longitude"], data["accuracy"]
        )
    Punch.objects.create(
        employee=employee,
        date=day,
        slot=shift.slot,
        modality=shift.modality,
        on_call=shift.on_call,
        kind=kind,
        occurred_at=now,
        **evidence,
    )
    return True
