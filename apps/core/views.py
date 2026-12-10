import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from apps.attendance.models import WorkCenter
from apps.core.forms import (
    HolidayForm,
    OperationalPolicyForm,
    WorkCenterEmployeesForm,
    WorkCenterForm,
)
from apps.core.models import OperationalPolicy
from apps.core.policies import get_operational_policy
from apps.leaves.models import Holiday

logger = logging.getLogger(__name__)

SECTIONS = (
    ("policies", "Horarios y políticas"),
    ("holidays", "Días festivos"),
    ("centers", "Centros de trabajo"),
)
SECTION_KEYS = {key for key, _ in SECTIONS}


def _require_superuser(user) -> None:
    if not user.is_active or not user.is_superuser:
        raise PermissionDenied


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def configuration_view(request):
    _require_superuser(request.user)
    section = request.GET.get("section") or request.POST.get("section") or "policies"
    if section not in SECTION_KEYS:
        section = "policies"

    policy_record, _ = OperationalPolicy.objects.get_or_create(pk=1)
    snapshot = get_operational_policy()

    policy_form = OperationalPolicyForm(instance=policy_record)
    holiday_form = HolidayForm()
    center_form = WorkCenterForm(
        initial={
            "radius_m": snapshot.default_center_radius_m,
            "max_accuracy_m": snapshot.default_center_max_accuracy_m,
        }
    )
    status_code = 200

    if request.method == "POST":
        if section == "policies":
            policy_form = OperationalPolicyForm(request.POST, instance=policy_record)
            if policy_form.is_valid():
                with transaction.atomic():
                    saved = policy_form.save(commit=False)
                    saved.pk = 1
                    saved.updated_by = request.user
                    saved.save()
                logger.info("operational_policy_updated actor=%s", request.user.pk)
                messages.success(request, "Políticas operativas y horarios actualizados.")
                return redirect(f"{reverse('core:configuration')}?section=policies")
            status_code = 400
        elif section == "holidays":
            holiday_form = HolidayForm(request.POST)
            if holiday_form.is_valid():
                holiday = holiday_form.save()
                logger.info("holiday_created holiday=%s actor=%s", holiday.pk, request.user.pk)
                messages.success(request, f"Día festivo registrado: {holiday.name}.")
                return redirect(f"{reverse('core:configuration')}?section=holidays")
            status_code = 400
        elif section == "centers":
            center_form = WorkCenterForm(request.POST)
            if center_form.is_valid():
                center = center_form.save()
                logger.info("work_center_created center=%s actor=%s", center.pk, request.user.pk)
                messages.success(request, f"Centro de trabajo registrado: {center.name}.")
                return redirect(f"{reverse('core:configuration')}?section=centers")
            status_code = 400

    return render(
        request,
        "core/configuration.html",
        {
            "section": section,
            "sections": SECTIONS,
            "policy_record": policy_record,
            "policy_form": policy_form,
            "holiday_form": holiday_form,
            "holidays": Holiday.objects.all(),
            "center_form": center_form,
            "centers": WorkCenter.objects.annotate(employee_count=Count("employees")),
        },
        status=status_code,
    )


@never_cache
@login_required
@require_POST
def toggle_holiday(request, pk: int):
    _require_superuser(request.user)
    holiday = get_object_or_404(Holiday, pk=pk)
    holiday.is_active = not holiday.is_active
    holiday.save(update_fields=("is_active",))
    logger.info(
        "holiday_toggled holiday=%s active=%s actor=%s",
        holiday.pk,
        holiday.is_active,
        request.user.pk,
    )
    state = "activado" if holiday.is_active else "desactivado"
    messages.success(request, f"Día festivo {state}: {holiday.name}.")
    return redirect(f"{reverse('core:configuration')}?section=holidays")


@never_cache
@login_required
@require_POST
def toggle_center(request, pk: int):
    _require_superuser(request.user)
    center = get_object_or_404(WorkCenter, pk=pk)
    center.is_active = not center.is_active
    center.save(update_fields=("is_active",))
    logger.info(
        "work_center_toggled center=%s active=%s actor=%s",
        center.pk,
        center.is_active,
        request.user.pk,
    )
    state = "activado" if center.is_active else "desactivado"
    messages.success(request, f"Centro de trabajo {state}: {center.name}.")
    return redirect(f"{reverse('core:configuration')}?section=centers")


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def center_employees(request, pk: int):
    _require_superuser(request.user)
    center = get_object_or_404(WorkCenter, pk=pk)
    if request.method == "POST":
        form = WorkCenterEmployeesForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                center.employees.set(form.cleaned_data["employees"])
            logger.info(
                "work_center_employees_updated center=%s count=%s actor=%s",
                center.pk,
                center.employees.count(),
                request.user.pk,
            )
            messages.success(request, f"Empleados autorizados actualizados para {center.name}.")
            return redirect(f"{reverse('core:configuration')}?section=centers")
        status_code = 400
    else:
        form = WorkCenterEmployeesForm(initial={"employees": center.employees.all()})
        status_code = 200
    return render(
        request,
        "core/center_employees.html",
        {"center": center, "form": form},
        status=status_code,
    )
