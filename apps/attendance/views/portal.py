from collections import defaultdict
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from apps.access_control.policies.approvals import require_active_employee
from apps.attendance.forms.punch import PunchForm
from apps.attendance.models import Punch
from apps.attendance.services.punch import current_shifts, register_punch
from apps.employees.models import Employee


def own_employee(queryset, user):
    return require_active_employee(user, queryset=queryset)


def render_attendance(request, employee, now, errors=()):
    history = Punch.objects.filter(employee=employee).select_related("center")[:60]
    cutoff = timezone.localdate(now) - timedelta(days=1)
    recent = defaultdict(set)
    for punch in history:
        if punch.date >= cutoff:
            recent[punch.date].add(punch.kind)
    centers = employee.attendance_centers.filter(is_active=True)
    rows = []
    if employee.requires_attendance:
        for day, shift in sorted(current_shifts(employee, now).items()):
            kinds = recent[day]
            rows.append(
                {
                    "shift": shift,
                    "entered": Punch.Kind.IN in kinds,
                    "complete": Punch.Kind.OUT in kinds,
                    "form": PunchForm(centers=centers, auto_id=f"punch-{day.isoformat()}-%s"),
                }
            )
    return render(
        request,
        "attendance/portal.html",
        {
            "rows": rows,
            "history": history,
            "centers": centers,
            "requires_attendance": employee.requires_attendance,
            "errors": errors,
        },
        status=400 if errors else 200,
    )


@sensitive_post_parameters("pin", "latitude", "longitude", "accuracy")
@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def attendance_portal(request):
    if request.method == "GET":
        employee = own_employee(Employee.objects.all(), request.user)
        return render_attendance(request, employee, timezone.now())

    with transaction.atomic():
        # Planning and punches serialize on the same employee row.
        employee = own_employee(Employee.objects.select_for_update(of=("self",)), request.user)
        if not employee.requires_attendance:
            raise PermissionDenied
        now = timezone.now()
        form = PunchForm(request.POST, centers=employee.attendance_centers.filter(is_active=True))
        if form.is_valid():
            try:
                created = register_punch(employee, form.cleaned_data, now)
            except ValidationError as exc:
                # Failed PIN attempts must commit even when the punch is rejected.
                form.add_error(None, exc)
            else:
                kind = Punch.Kind(form.cleaned_data["kind"]).label
                if created:
                    messages.success(
                        request, f"{kind} registrada a las {timezone.localtime(now):%H:%M}."
                    )
                else:
                    messages.info(
                        request, f"La {kind.lower()} de esta jornada ya estaba registrada."
                    )
                return redirect("attendance:portal")

    return render_attendance(request, employee, now, form.errors.values())
