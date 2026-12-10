from django.urls import path

from .views import center_employees, configuration_view, toggle_center, toggle_holiday

app_name = "core"

urlpatterns = [
    path("", configuration_view, name="configuration"),
    path("festivos/<int:pk>/estado/", toggle_holiday, name="toggle_holiday"),
    path("centros/<int:pk>/estado/", toggle_center, name="toggle_center"),
    path("centros/<int:pk>/empleados/", center_employees, name="center_employees"),
]
