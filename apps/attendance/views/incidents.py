from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_http_methods

from apps.access_control.policies.approvals import (
    get_reviewable_employees as reviewable_employees,
)
from apps.attendance.forms.incidents import IncidentPeriod, JustifyForm, ReviewForm
from apps.attendance.models import IncidentKind, Justification, Punch
from apps.attendance.services.incidents import detect_incidents
from apps.employees.models import Employee

from .portal import own_employee


def incident_rows(employees, start, end, now):
    rows = {
        (incident.employee.pk, incident.date, incident.kind): incident
        for incident in detect_incidents(employees, start, end, now)
    }
    for case in Justification.objects.filter(
        employee__in=employees, date__range=(start, end)
    ).select_related("employee"):
        rows[case.employee_id, case.date, case.kind] = case
    return sorted(
        rows.values(), key=lambda row: (-row.date.toordinal(), row.employee.full_name, row.kind)
    )


@never_cache
@login_required
@require_GET
def incidents(request):
    actor = own_employee(Employee.objects.all(), request.user)
    team = reviewable_employees(actor)
    team_available = team.exists()
    team_view = request.GET.get("scope") == "team"
    if team_view and not team_available:
        raise PermissionDenied
    now = timezone.now()
    today = timezone.localdate(now)
    start = today - timedelta(days=6)
    end = today
    form = IncidentPeriod(initial={"start": start, "end": end})
    rows = []
    if "start" in request.GET or "end" in request.GET:
        form = IncidentPeriod(request.GET)
    if not form.is_bound or form.is_valid():
        if form.is_bound:
            start, end = form.cleaned_data["start"], form.cleaned_data["end"]
        employees = team if team_view else Employee.objects.filter(pk=actor.pk)
        rows = incident_rows(employees, start, end, now)
    page = Paginator(rows, 25).get_page(request.GET.get("page"))
    return render(
        request,
        "attendance/incidents.html",
        {
            "form": form,
            "team_view": team_view,
            "team_available": team_available,
            "page": page,
            "start": start,
            "end": end,
        },
        status=400 if form.errors else 200,
    )


def find_incident(employee, day, kind, now):
    saved = (
        Justification.objects.filter(employee=employee, date=day, kind=kind)
        .select_related("slot", "entry", "reviewed_by")
        .first()
    )
    if saved is not None:
        return saved
    for incident in detect_incidents([employee], day, day, now):
        if incident.kind == kind:
            return incident
    raise Http404


def render_incident(request, incident, form, mine, status=200):
    punches = Punch.objects.filter(employee=incident.employee, date=incident.date)
    return render(
        request,
        "attendance/incident.html",
        {
            "incident": incident,
            "form": form,
            "mine": mine,
            "punches": punches,
        },
        status=status,
    )


@sensitive_post_parameters("reason", "note")
@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def incident_detail(request, employee_id, day, kind):
    try:
        day = date.fromisoformat(day)
        kind = IncidentKind(kind)
    except ValueError as exc:
        raise Http404 from exc
    actor = own_employee(Employee.objects.all(), request.user)
    mine = employee_id == actor.pk
    employees = Employee.objects.filter(pk=actor.pk) if mine else reviewable_employees(actor)
    employee = get_object_or_404(employees, pk=employee_id)
    if request.method == "GET":
        incident = find_incident(employee, day, kind, timezone.now())
        form = None
        if mine and not isinstance(incident, Justification):
            form = JustifyForm()
        elif not mine and getattr(incident, "decision", None) == Justification.Decision.PENDING:
            form = ReviewForm()
        return render_incident(request, incident, form, mine)

    # Share the employee lock with changes to the shift and its clock events.
    with transaction.atomic():
        employee = get_object_or_404(employees.select_for_update(of=("self",)), pk=employee.pk)
        now = timezone.now()
        incident = find_incident(employee, day, kind, now)
        submitted = isinstance(incident, Justification)
        if mine:
            if submitted:
                return render_incident(request, incident, None, mine, status=409)
            form = JustifyForm(request.POST)
            if form.is_valid():
                Justification.objects.create(
                    employee=employee,
                    date=day,
                    kind=kind,
                    slot=incident.slot,
                    modality=incident.modality,
                    on_call=incident.on_call,
                    entry=incident.entry,
                    reason=form.cleaned_data["reason"],
                )
                messages.success(request, "Justificación enviada a tu jefatura.")
        else:
            if not submitted or incident.decision != Justification.Decision.PENDING:
                return render_incident(request, incident, None, mine, status=409)
            form = ReviewForm(request.POST)
            if form.is_valid():
                incident.decision = form.cleaned_data["decision"]
                incident.note = form.cleaned_data["note"]
                incident.reviewed_by = request.user
                incident.reviewed_at = now
                incident.save(update_fields=("decision", "note", "reviewed_by", "reviewed_at"))
                messages.success(request, "Decisión guardada.")
        if form.errors:
            return render_incident(request, incident, form, mine, status=400)
    return redirect("attendance:incident", employee_id=employee.pk, day=day.isoformat(), kind=kind)
