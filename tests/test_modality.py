import pytest

from apps.planning.domain.modality import (
    ModalityError,
    WorkModality,
    allowed_modalities,
    validate_assignment,
    validate_work_location,
)


@pytest.mark.parametrize(
    "department",
    ["Reservas", "Atención al Cliente", "Atención a Clientes", "  ATENCION   AL CLIENTE "],
)
def test_department_can_choose_either_modality_and_onsite_guard(department):
    assert allowed_modalities(department) == (WorkModality.ONSITE, WorkModality.HOME_OFFICE)
    validate_assignment(department, WorkModality.ONSITE, True)


def test_other_departments_only_allow_onsite_without_guard():
    assert allowed_modalities("Sistemas") == (WorkModality.ONSITE,)
    validate_assignment("Sistemas", WorkModality.ONSITE, False)
    with pytest.raises(ModalityError):
        validate_assignment("Sistemas", WorkModality.HOME_OFFICE, False)
    with pytest.raises(ModalityError):
        validate_assignment("Sistemas", WorkModality.ONSITE, True)


def test_work_location_for_attendance():
    with pytest.raises(ModalityError):
        validate_work_location(WorkModality.ONSITE, None)
    with pytest.raises(ModalityError):
        validate_work_location(WorkModality.HOME_OFFICE, "centro")
    validate_work_location(WorkModality.ONSITE, "centro")
    validate_work_location(WorkModality.HOME_OFFICE, None)
