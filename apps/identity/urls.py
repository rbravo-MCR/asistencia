from django.urls import path

from apps.identity.views.auth import (
    MCRLoginView,
    MCRLogoutView,
    dashboard_view,
    first_password,
)

urlpatterns = [
    path("primer-acceso/", first_password, name="first_password"),
    path(
        "login/",
        MCRLoginView.as_view(),
        name="login",
    ),
    path(
        "logout/",
        MCRLogoutView.as_view(),
        name="logout",
    ),
    path(
        "dashboard/",
        dashboard_view,
        name="dashboard",
    ),
]
