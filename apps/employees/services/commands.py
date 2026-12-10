from dataclasses import dataclass
from datetime import date
from uuid import UUID


@dataclass(frozen=True, slots=True)
class OnboardEmployeeCommand:
    email: str
    password: str | None
    employee_number: str
    first_name: str
    last_name: str
    department_id: UUID
    category: str
    hired_at: date
    requires_attendance: bool = True
    attendance_exemption_reason: str = ""
    birth_date: date | None = None
    position_id: int | None = None
    manager_id: UUID | None = None
    address: str = ""
    rfc: str = ""
    mobile: str = ""
    nss: str = ""
    clabe: str = ""
    bank: str = ""
