from datetime import date, timedelta
from typing import ClassVar

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from apps.employees.models import Employee

from .audit import record_shift_change, shift_snapshot
from .domain.modality import ModalityError, WorkModality, validate_assignment
from .models import ShiftAssignment, ShiftSlot
from .scheduling import (
    ordinary_onsite_window,
    ordinary_schedule_error,
    overlaps_adjacent_day,
    persist_standard_slot,
    standard_slot,
)
from .views import employees_for, week_view


def monday_of(day):
    return day - timedelta(days=day.weekday())


class SlotForm(forms.ModelForm):
    class Meta:
        model = ShiftSlot
        fields = ("label", "date", "start", "end")
        widgets: ClassVar = {
            "date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "start": forms.TimeInput(attrs={"type": "time"}),
            "end": forms.TimeInput(attrs={"type": "time"}),
        }

    def clean(self):
        values = super().clean()
        if values.get("start") and values["start"] == values.get("end"):
            self.add_error("end", "La salida debe ser distinta de la entrada.")
        if values.get("date") and monday_of(values["date"]) > date.max - timedelta(days=6):
            self.add_error("date", "Selecciona una fecha en una semana completa.")
        return values


def calendar_url(day):
    return reverse("planning:week") + "?week=" + day.isoformat()


def render_calendar(request, day, form=None):
    monday = monday_of(day)
    sunday = monday + timedelta(days=6)
    people = employees_for(request.user)
    columns = {monday + timedelta(days=i): {"slots": [], "unscheduled": []} for i in range(7)}
    bookings = ShiftAssignment.objects.filter(
        employee__in=people, date__range=(monday, sunday)
    ).select_related("employee")
    occupants = {}
    for booking in bookings.order_by("employee__last_name", "employee__first_name", "pk"):
        if booking.slot_id is None:
            columns[booking.date]["unscheduled"].append(booking)
        else:
            occupants.setdefault(booking.slot_id, []).append(booking)
    for slot in ShiftSlot.objects.filter(date__range=(monday, sunday)):
        columns[slot.date]["slots"].append((slot, occupants.get(slot.pk, [])))
    onsite_start, onsite_end = ordinary_onsite_window()
    for day, column in columns.items():
        if day.weekday() < 5 and not any(
            (slot.start, slot.end) == (onsite_start, onsite_end) for slot, _ in column["slots"]
        ):
            column["slots"].insert(0, (standard_slot(day), []))
    return render(
        request,
        "planning/calendar.html",
        {
            "monday": monday,
            "sunday": sunday,
            "onsite_start": onsite_start,
            "onsite_end": onsite_end,
            "days": columns.items(),
            "people": people,
            "previous": monday - timedelta(days=7)
            if monday > date.min + timedelta(days=6)
            else None,
            "following": monday + timedelta(days=7)
            if monday <= date.max - timedelta(days=13)
            else None,
            "slot_form": form if form is not None else SlotForm(initial={"date": day}),
        },
    )


@login_required
@permission_required("planning.assign_shifts", raise_exception=True)
@require_GET
def week(request):
    if "employee" in request.GET:  # Existing bookmarks for the individual editor.
        return week_view(request)
    try:
        day = date.fromisoformat(request.GET.get("week", timezone.localdate().isoformat()))
        if monday_of(day) > date.max - timedelta(days=6):
            raise ValueError
    except ValueError:
        messages.error(request, "Selecciona una fecha válida para ver la semana.")
        return redirect("planning:week")
    return render_calendar(request, day)


@login_required
@permission_required(("planning.assign_shifts", "planning.add_shiftslot"), raise_exception=True)
@require_POST
def create_slot(request):
    form = SlotForm(request.POST)
    if form.is_valid():
        try:
            with transaction.atomic():
                slot = form.save()
        except IntegrityError:
            form.add_error(None, "Ya existe un turno con estos datos.")
        else:
            messages.success(request, "Turno creado.")
            return redirect(calendar_url(slot.date))
    return render_calendar(request, form.cleaned_data.get("date") or timezone.localdate(), form)


@login_required
@permission_required("planning.assign_shifts", raise_exception=True)
@require_POST
def assign_slot(request, pk=None, day=None):
    if day is not None:
        try:
            target = date.fromisoformat(day)
            if target.weekday() >= 5 or monday_of(target) > date.max - timedelta(days=6):
                raise ValueError
        except ValueError as exc:
            raise Http404 from exc
        slot = standard_slot(target)
    else:
        slot = get_object_or_404(ShiftSlot, pk=pk)
    employee_field = forms.UUIDField()
    try:
        employee_id = employee_field.clean(request.POST.get("employee"))
    except forms.ValidationError:
        messages.error(request, "Selecciona un empleado.")
        return redirect(calendar_url(slot.date))
    with transaction.atomic():
        employee = get_object_or_404(
            Employee.objects.select_for_update(of=("self",)).select_related("department"),
            pk=employee_id,
            pk__in=employees_for(request.user).values("pk"),
        )
        if slot.pk is None:
            slot = persist_standard_slot(slot)
        assignment = (
            ShiftAssignment.objects.filter(employee=employee, date=slot.date)
            .select_related("slot")
            .first()
        )
        if assignment and assignment.slot_id == slot.pk:
            messages.info(request, f"{employee.full_name} ya tiene este turno.")
        elif str(
            assignment.slot_id if assignment and assignment.slot_id else ""
        ) != request.POST.get("previous", ""):
            messages.error(request, "La asignación cambió. Revisa el calendario actualizado.")
        elif overlaps_adjacent_day(employee, slot):
            messages.error(request, f"El horario se cruza con otro turno de {employee.full_name}.")
        else:
            before = shift_snapshot(assignment)
            if assignment is None:
                assignment = ShiftAssignment(
                    employee=employee, date=slot.date, modality=WorkModality.ONSITE
                )
            try:
                error = ordinary_schedule_error(
                    slot.date, assignment.modality, assignment.on_call, slot
                )
                if error:
                    raise ModalityError(error)
                validate_assignment(
                    employee.department.name, assignment.modality, assignment.on_call
                )
            except ModalityError as exc:
                messages.error(
                    request, f"{exc} Actualiza primero la modalidad en la vista por empleado."
                )
            else:
                assignment.slot = slot
                assignment.save()
                record_shift_change(employee, request.user, slot.date, before, assignment)
                messages.success(request, f"{employee.full_name} asignado a {slot.label}.")
    return redirect(calendar_url(slot.date))
