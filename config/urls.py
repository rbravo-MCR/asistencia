from django.urls import include, path

from config.api import api

urlpatterns = [
    path("api/v1/", api.urls),
    path("", include("apps.identity.urls")),
    path("departamentos/", include("apps.departments.urls_portal")),
    path("asistencia/", include("apps.attendance.urls")),
    path("solicitudes/", include("apps.leaves.urls")),
    path("gestion/reportes/", include("apps.reporting.urls")),
    path("gestion/roles/", include("apps.access_control.urls")),
    path("gestion/configuracion/", include("apps.core.urls")),
    path("turnos/", include("apps.planning.urls")),
    path("puestos/", include("apps.positions.urls")),
    path("empleados/", include("apps.employees.urls")),
]
