from django.urls import path

from .views import period_report_view

app_name = "reporting"

urlpatterns = [
    path("", period_report_view, name="period_report"),
]
