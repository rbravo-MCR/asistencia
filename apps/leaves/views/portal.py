from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from apps.access_control.policies.approvals import is_hr_user, require_active_employee
from apps.leaves.domain.workflow import (
    ApprovalPermissionError,
    CancellationNotAllowedError,
    InvalidTransitionError,
    LeaveDomainError,
    LeaveKind,
    LeaveStatus,
)
from apps.leaves.forms import (
    CancelRequestForm,
    DecisionForm,
    PermitRequestForm,
    VacationRequestForm,
)
from apps.leaves.models import BalanceMovement, LeaveRequest
from apps.leaves.policies import DjangoApprovalPolicy
from apps.leaves.services import (
    CancelCommand,
    DecisionCommand,
    SubmitLeaveCommand,
    cancel_leave_request,
    decide_leave_request,
    get_or_create_balance,
    submit_leave_request,
)


def _employee_portal(request, *, kind: LeaveKind, form_class, template_name: str, redirect_name: str):
    employee = require_active_employee(request.user)
    form = form_class()
    status_code = 200

    if request.method == "POST":
        form = form_class(request.POST)
        if form.is_valid():
            command = SubmitLeaveCommand(
                kind=kind,
                start_date=form.cleaned_data["start_date"],
                end_date=form.cleaned_data["end_date"],
                reason=form.cleaned_data["reason"],
                permit_type=form.cleaned_data.get("permit_type", ""),
            )
            try:
                created = submit_leave_request(employee, command, actor_user=request.user)
            except LeaveDomainError as exc:
                form.add_error(None, str(exc))
                status_code = 400
            else:
                messages.success(
                    request,
                    f"Solicitud #{created.pk} enviada a tu jefatura para autorización.",
                )
                return redirect(redirect_name)
        else:
            status_code = 400

    requests_qs = LeaveRequest.objects.filter(employee=employee, kind=kind)
    page = Paginator(requests_qs, 15).get_page(request.GET.get("page"))

    context = {
        "form": form,
        "page": page,
        "employee": employee,
    }
    if kind == LeaveKind.VACATION:
        context["balance"] = get_or_create_balance(employee)
        context["movements"] = BalanceMovement.objects.filter(employee=employee).select_related(
            "actor", "leave_request"
        )[:20]

    return render(request, template_name, context, status=status_code)


@sensitive_post_parameters("reason")
@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def vacations(request):
    return _employee_portal(
        request,
        kind=LeaveKind.VACATION,
        form_class=VacationRequestForm,
        template_name="leaves/vacations.html",
        redirect_name="leaves:vacations",
    )


@sensitive_post_parameters("reason")
@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def permits(request):
    return _employee_portal(
        request,
        kind=LeaveKind.PERMIT,
        form_class=PermitRequestForm,
        template_name="leaves/permits.html",
        redirect_name="leaves:permits",
    )


def _detail_context(request, leave_request, *, policy, decision_form=None, cancel_form=None):
    today = timezone.localdate()
    can_manager = (
        leave_request.status == LeaveStatus.PENDING_MANAGER
        and policy.can_manager_review(request.user, leave_request.employee)
    )
    can_director = (
        leave_request.status == LeaveStatus.PENDING_DIRECTOR
        and policy.can_director_review(request.user, leave_request.employee)
    )
    can_decide = can_manager or can_director
    approve_label = "Autorizar solicitud" if can_manager else "Dar visto bueno"
    can_cancel = policy.cancellation_stage(request.user, leave_request, today) is not None

    if can_decide and decision_form is None:
        decision_form = DecisionForm(approve_label=approve_label)
    if can_cancel and cancel_form is None:
        cancel_form = CancelRequestForm()

    balance = (
        get_or_create_balance(leave_request.employee)
        if leave_request.kind == LeaveKind.VACATION
        else None
    )
    return {
        "leave_request": leave_request,
        "events": leave_request.events.select_related("actor"),
        "movements": leave_request.balance_movements.select_related("actor"),
        "hr_notifications": leave_request.hr_notifications.select_related(
            "triggered_by", "acknowledged_by"
        ),
        "balance": balance,
        "can_decide": can_decide,
        "can_manager": can_manager,
        "can_director": can_director,
        "can_cancel": can_cancel,
        "is_hr": is_hr_user(request.user),
        "decision_form": decision_form,
        "cancel_form": cancel_form,
    }


@sensitive_post_parameters("note", "reason")
@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def request_detail(request, pk: int):
    policy = DjangoApprovalPolicy()
    leave_request = get_object_or_404(
        LeaveRequest.objects.select_related("employee", "employee__department", "submitted_by"),
        pk=pk,
    )
    if not policy.can_view(request.user, leave_request):
        raise Http404

    if request.method == "GET":
        return render(
            request,
            "leaves/detail.html",
            _detail_context(request, leave_request, policy=policy),
        )

    action = request.POST.get("action")
    if action == "decide":
        approve_label = (
            "Autorizar solicitud"
            if leave_request.status == LeaveStatus.PENDING_MANAGER
            else "Dar visto bueno"
        )
        form = DecisionForm(request.POST, approve_label=approve_label)
        if not form.is_valid():
            return render(
                request,
                "leaves/detail.html",
                _detail_context(request, leave_request, policy=policy, decision_form=form),
                status=400,
            )
        try:
            updated = decide_leave_request(
                leave_request.pk,
                DecisionCommand(
                    decision=form.cleaned_data["decision"],
                    note=form.cleaned_data["note"],
                ),
                actor_user=request.user,
                policy=policy,
            )
        except InvalidTransitionError as exc:
            form.add_error(None, str(exc))
            return render(
                request,
                "leaves/detail.html",
                _detail_context(request, leave_request, policy=policy, decision_form=form),
                status=409,
            )
        except ApprovalPermissionError as exc:
            raise PermissionDenied(str(exc)) from exc
        except LeaveDomainError as exc:
            form.add_error(None, str(exc))
            return render(
                request,
                "leaves/detail.html",
                _detail_context(request, leave_request, policy=policy, decision_form=form),
                status=400,
            )

        messages.success(request, f"Decisión registrada: {updated.get_status_display()}.")
        return redirect("leaves:detail", pk=leave_request.pk)

    if action == "cancel":
        form = CancelRequestForm(request.POST)
        if not form.is_valid():
            return render(
                request,
                "leaves/detail.html",
                _detail_context(request, leave_request, policy=policy, cancel_form=form),
                status=400,
            )
        try:
            cancel_leave_request(
                leave_request.pk,
                CancelCommand(reason=form.cleaned_data["reason"]),
                actor_user=request.user,
                policy=policy,
            )
        except InvalidTransitionError as exc:
            form.add_error(None, str(exc))
            return render(
                request,
                "leaves/detail.html",
                _detail_context(request, leave_request, policy=policy, cancel_form=form),
                status=409,
            )
        except CancellationNotAllowedError as exc:
            raise PermissionDenied(str(exc)) from exc
        except LeaveDomainError as exc:
            form.add_error(None, str(exc))
            return render(
                request,
                "leaves/detail.html",
                _detail_context(request, leave_request, policy=policy, cancel_form=form),
                status=400,
            )

        messages.success(request, "Solicitud cancelada y saldo actualizado.")
        return redirect("leaves:detail", pk=leave_request.pk)

    return render(
        request,
        "leaves/detail.html",
        _detail_context(request, leave_request, policy=policy),
        status=400,
    )
