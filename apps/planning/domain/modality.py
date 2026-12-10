"""Reglas de modalidad para planificación y validación de centros en marcajes."""

import unicodedata
from enum import StrEnum


class WorkModality(StrEnum):
    ONSITE = "ONSITE"
    HOME_OFFICE = "HOME_OFFICE"


MODALITY_LABELS = {WorkModality.ONSITE: "Presencial", WorkModality.HOME_OFFICE: "Home Office"}
FLEXIBLE_DEPARTMENTS = {"reservas", "atencion al cliente", "atencion a clientes"}


class ModalityError(ValueError):
    pass


def allowed_modalities(department_name: str) -> tuple[WorkModality, ...]:
    normalized = unicodedata.normalize("NFD", department_name.casefold())
    name = "".join(char for char in normalized if not unicodedata.combining(char))
    if " ".join(name.split()) in FLEXIBLE_DEPARTMENTS:
        return (WorkModality.ONSITE, WorkModality.HOME_OFFICE)
    return (WorkModality.ONSITE,)


def validate_assignment(department_name: str, modality: str, on_call: bool) -> None:
    modes = allowed_modalities(department_name)
    if modality not in modes:
        raise ModalityError("La modalidad no está disponible para este departamento.")
    if on_call and WorkModality.HOME_OFFICE not in modes:
        raise ModalityError("Este departamento no tiene guardias.")


def validate_work_location(modality: WorkModality, location_id: str | None) -> None:
    if modality == WorkModality.ONSITE and not location_id:
        raise ModalityError("El turno presencial requiere un centro de trabajo")
    if modality == WorkModality.HOME_OFFICE and location_id is not None:
        raise ModalityError("Home Office no debe almacenar un centro de trabajo")
