from datetime import date, timedelta
from urllib.parse import urlencode

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from apps.access_control.policies.employee_access import get_accessible_employees
from apps.employees.models import Employee

from .audit import record_shift_change, shift_snapshot
from .forms import DayForm
from .models import ShiftAssignment, ShiftChange
from .scheduling import persist_standard_slot


class WeekFilter(forms.Form):
    employee = forms.ModelChoiceField(
        label="Empleado", queryset=Employee.objects.none(), empty_label="Selecciona un empleado"
    )
    week = forms.DateField(
        label="Semana del", widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})
    )

    def clean_week(self):
        day = self.cleaned_data["week"]
        if day > date.max - timedelta(days=6):
            raise forms.ValidationError("Selecciona una semana completa.")
        return day - timedelta(days=day.weekday())


def employees_for(user):
    return get_accessible_employees(user).filter(is_active=True).select_related("department")


def render_week(request, selection, day_error=None):
    filters = WeekFilter(selection, initial={"week": timezone.localdate()})
    filters.fields["employee"].queryset = employees_for(request.user)
    rows = []
    employee = None
    if filters.is_bound and filters.is_valid():
        employee = filters.cleaned_data["employee"]
        week = filters.cleaned_data["week"]
        assignments = {
            item.date: item
            for item in ShiftAssignment.objects.filter(
                employee=employee, date__range=(week, week + timedelta(days=6))
            )
        }
        for offset in range(7):
            day = week + timedelta(days=offset)
            item = assignments.get(day)
            form = DayForm(
                employee=employee,
                day=day,
                auto_id=f"day-{offset}-%s",
                initial={"modality": item.modality, "on_call": item.on_call, "slot": item.slot_id}
                if item
                else None,
            )
            if day_error and day_error[0] == day:
                form = day_error[1]
            rows.append((day, form, item))
    return render(
        request,
        "planning/week.html",
        {
            "filters": filters,
            "employee": employee,
            "rows": rows,
            "has_employees": filters.fields["employee"].queryset.exists(),
        },
        status=400 if day_error else 200,
    )


@login_required
@permission_required("planning.assign_shifts", raise_exception=True)
@require_GET
def week_view(request):
    return render_week(request, request.GET or None)


@login_required
@permission_required("planning.assign_shifts", raise_exception=True)
@require_GET
def shift_changes(request):
    changes = ShiftChange.objects.filter(
        employee__in=get_accessible_employees(request.user)
    ).select_related("employee", "actor")
    page = Paginator(changes, 30).get_page(request.GET.get("page"))
    return render(request, "planning/changes.html", {"page": page})


@login_required
@permission_required("planning.assign_shifts", raise_exception=True)
@require_POST
def save_day(request, employee_id, day):
    try:
        target = date.fromisoformat(day)
    except ValueError as exc:
        raise Http404 from exc
    week = target - timedelta(days=target.weekday())
    if week > date.max - timedelta(days=6):
        raise Http404
    selection = {"employee": str(employee_id), "week": week.isoformat()}
    with transaction.atomic():
        # Serialize edits with transfers and check the current employee scope inside the transaction.
        employee = get_object_or_404(
            Employee.objects.select_for_update().select_related("department"),
            pk=employee_id,
            pk__in=employees_for(request.user).values("pk"),
        )
        current = (
            ShiftAssignment.objects.filter(employee=employee, date=target)
            .select_related("slot")
            .first()
        )
        current_slot = current.slot_id if current else None
        form = DayForm(
            request.POST,
            employee=employee,
            day=target,
            auto_id=f"day-{target.weekday()}-%s",
        )
        form.is_valid()
        if "previous_slot" in request.POST and request.POST["previous_slot"] != str(
            current_slot or ""
        ):
            form.add_error("slot", "El horario cambió. Recarga la semana antes de guardar.")
        if form.errors:
            if request.htmx:
                return render(
                    request,
                    "planning/day.html",
                    {
                        "day": target,
                        "employee": employee,
                        "form": form,
                        "assignment": current,
                    },
                )
            return render_week(request, selection, (target, form))
        before = shift_snapshot(current)
        mode = form.cleaned_data["modality"]
        if mode:
            defaults = {"modality": mode, "on_call": form.cleaned_data["on_call"]}
            slot = form.cleaned_data["slot"]
            if slot is not None and slot.pk is None:
                defaults["slot"] = persist_standard_slot(slot)
            elif "slot" in request.POST:
                defaults["slot"] = slot
            current, _ = ShiftAssignment.objects.update_or_create(
                employee=employee,
                date=target,
                defaults=defaults,
            )
        else:
            ShiftAssignment.objects.filter(employee=employee, date=target).delete()
            current = None
        record_shift_change(employee, request.user, target, before, current)
    feedback = "Turno guardado."
    if not current:
        feedback = "Día sin turno."
    elif not current.slot_id:
        feedback = "Modalidad guardada. Falta elegir el horario."
    if request.htmx:
        return render(
            request,
            "planning/day.html",
            {
                "day": target,
                "employee": employee,
                "saved": feedback,
                "assignment": current,
                "form": DayForm(
                    employee=employee,
                    day=target,
                    initial={**form.cleaned_data, "slot": current.slot_id if current else None},
                    auto_id=f"day-{target.weekday()}-%s",
                ),
            },
        )
    messages.success(request, f"{target:%d/%m/%Y} · {feedback}")
    return redirect(f"{reverse('planning:employee_week')}?{urlencode(selection)}")
