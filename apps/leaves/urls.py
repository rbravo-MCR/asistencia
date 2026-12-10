from django.urls import path

from .views import (
    acknowledge_notification,
    approvals_inbox,
    permits,
    request_detail,
    vacation_balances,
    vacations,
)

app_name = "leaves"

urlpatterns = [
    path("vacaciones/", vacations, name="vacations"),
    path("permisos/", permits, name="permits"),
    path("aprobaciones/", approvals_inbox, name="approvals"),
    path("saldos/", vacation_balances, name="balances"),
    path(
        "notificaciones/<int:pk>/enterado/",
        acknowledge_notification,
        name="acknowledge_notification",
    ),
    path("<int:pk>/", request_detail, name="detail"),
]
