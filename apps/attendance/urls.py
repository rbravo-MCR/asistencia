from django.urls import path

from .views.incidents import incident_detail, incidents
from .views.portal import attendance_portal

app_name = "attendance"

urlpatterns = [
    path("", attendance_portal, name="portal"),
    path("justificaciones/", incidents, name="incidents"),
    path(
        "justificaciones/<uuid:employee_id>/<str:day>/<str:kind>/", incident_detail, name="incident"
    ),
]
