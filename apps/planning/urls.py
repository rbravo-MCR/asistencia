from django.urls import path

from . import calendar, views

app_name = "planning"
urlpatterns = [
    path("", calendar.week, name="week"),
    path("cambios/", views.shift_changes, name="changes"),
    path("por-empleado/", views.week_view, name="employee_week"),
    path("crear/", calendar.create_slot, name="create_slot"),
    path("presencial/<str:day>/", calendar.assign_slot, name="assign_standard"),
    path("asignar/<int:pk>/", calendar.assign_slot, name="assign_slot"),
    path("<uuid:employee_id>/<str:day>/", views.save_day, name="save_day"),
]
