from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from apps.identity.forms import LoginForm
from apps.identity.forms.first_password import FirstPasswordForm
from apps.identity.models import User
from apps.reporting.services import build_dashboard_summary


class MCRLoginView(LoginView):
    """Gestiona la autenticación de usuarios."""

    template_name = "registration/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def get_success_url(self):
        if self.request.user.must_change_password:
            return reverse("first_password")
        return super().get_success_url()


class MCRLogoutView(LogoutView):
    """Cierra la sesión del usuario."""

    next_page = "login"


@never_cache
@login_required
def dashboard_view(request):
    """Presenta la pantalla inicial adaptada al rol del usuario autenticado."""

    summary = build_dashboard_summary(request.user)
    return render(
        request,
        "pages/dashboard.html",
        {"page_title": "Dashboard", **summary},
    )


@login_required
@never_cache
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def first_password(request):
    if not request.user.must_change_password:
        return redirect("dashboard")

    form = FirstPasswordForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = User.objects.select_for_update().get(pk=request.user.pk)
            if not user.must_change_password or not user.is_active:
                return redirect("login")
            user.set_password(form.cleaned_data["password"])
            user.must_change_password = False
            user.save(update_fields=["password", "must_change_password", "updated_at"])
        update_session_auth_hash(request, user)
        return redirect("dashboard")
    return render(request, "registration/first_password.html", {"form": form})
