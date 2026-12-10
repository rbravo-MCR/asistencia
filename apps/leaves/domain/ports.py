from datetime import date, datetime
from typing import Any, Protocol

from .workflow import ApprovalStage, NotificationEvent


class Clock(Protocol):
    """Puerto de reloj para pruebas deterministas."""

    def now(self) -> datetime: ...

    def today(self) -> date: ...


class ApprovalPolicy(Protocol):
    """Puerto de autorización para el flujo de aprobaciones."""

    def can_manager_review(self, actor_user: Any, employee: Any) -> bool: ...

    def can_director_review(self, actor_user: Any, employee: Any) -> bool: ...

    def cancellation_stage(
        self, actor_user: Any, leave_request: Any, today: date
    ) -> ApprovalStage | None: ...

    def can_view(self, actor_user: Any, leave_request: Any) -> bool: ...


class HrNotifier(Protocol):
    """Puerto para emitir notificaciones a Recursos Humanos."""

    def notify(
        self,
        leave_request: Any,
        event: NotificationEvent,
        actor_user: Any,
        note: str = "",
    ) -> Any: ...
