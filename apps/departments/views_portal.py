from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db import IntegrityError, transaction
from django.core.exceptions import ValidationError
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse, reverse_lazy
from django.utils.functional import cached_property
from django.views.generic import CreateView, DetailView, ListView, UpdateView, View

from apps.departments.forms.portal import (
    DepartmentForm,
    DepartmentSupervisorForm,
)
from apps.departments.models import Department, DepartmentSupervisor

class PortalAccessMixin(LoginRequiredMixin, PermissionRequiredMixin):
    login_url = "login"
    raise_exception = False


class DepartmentListView(PortalAccessMixin, ListView):
    permission_required = "departments.view_department"
    model = Department
    template_name = "departments/list.html"
    context_object_name = "departments"
    paginate_by = 15

    def get_queryset(self):
        qs = Department.objects.all().order_by("name")
        search = self.request.GET.get("q", "").strip()[:100]
        if search:
            qs = qs.filter(name__icontains=search)
        status = self.request.GET.get("status", "")
        states = {"active": True, "inactive": False, "unknown": None}
        if status in states:
            qs = qs.filter(is_active=states[status])
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["search"] = self.request.GET.get("q", "")[:100]
        context["status"] = self.request.GET.get("status", "")
        context["can_add"] = self.request.user.has_perm("departments.add_department")
        context["can_change"] = self.request.user.has_perm("departments.change_department")
        return context


class DepartmentDetailView(PortalAccessMixin, DetailView):
    permission_required = "departments.view_department"
    model = Department
    template_name = "departments/detail.html"
    context_object_name = "department"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["assignments"] = DepartmentSupervisor.objects.filter(
            department=self.object
        ).select_related("employee")
        context["can_assign"] = self.request.user.has_perm(
            "departments.add_departmentsupervisor"
        )
        context["can_remove"] = self.request.user.has_perm(
            "departments.delete_departmentsupervisor"
        )
        context["can_change"] = self.request.user.has_perm("departments.change_department")
        return context


class DepartmentCreateView(PortalAccessMixin, CreateView):
    permission_required = "departments.add_department"
    model = Department
    form_class = DepartmentForm
    template_name = "departments/form.html"
    success_url = reverse_lazy("departments:list")

    def form_valid(self, form):
        messages.success(self.request, "Departamento creado correctamente.")
        return super().form_valid(form)


class DepartmentUpdateView(PortalAccessMixin, UpdateView):
    permission_required = "departments.change_department"
    model = Department
    form_class = DepartmentForm
    template_name = "departments/form.html"
    success_url = reverse_lazy("departments:list")

    def form_valid(self, form):
        messages.success(self.request, "Departamento actualizado correctamente.")
        return super().form_valid(form)


class SupervisorAssignView(PortalAccessMixin, CreateView):
    permission_required = "departments.add_departmentsupervisor"
    model = DepartmentSupervisor
    form_class = DepartmentSupervisorForm
    template_name = "departments/supervisor_form.html"

    @cached_property
    def department(self):
        return get_object_or_404(Department, pk=self.kwargs["pk"])

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["department"] = self.department
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["department"] = self.department
        return context

    def form_valid(self, form):
        try:
            with transaction.atomic():
                obj = form.save(commit=False)
                if hasattr(obj, "assigned_by_id"):
                    obj.assigned_by = self.request.user
                obj.full_clean()
                obj.save()
        except (IntegrityError, ValidationError, ValueError):
            form.add_error(None, "No se pudo asignar: revisa elegibilidad y duplicados.")
            return self.form_invalid(form)
        messages.success(self.request, "Supervisor asignado correctamente.")
        return HttpResponseRedirect(self.get_success_url())

    def get_success_url(self):
        return reverse("departments:detail", kwargs={"pk": self.department.pk})


class SupervisorRemoveView(PortalAccessMixin, View):
    permission_required = "departments.delete_departmentsupervisor"

    def post(self, request, pk, assignment_pk):
        assignment = get_object_or_404(
            DepartmentSupervisor, pk=assignment_pk, department_id=pk
        )
        assignment.delete()
        messages.success(request, "Asignación de supervisor retirada.")
        return HttpResponseRedirect(reverse("departments:detail", kwargs={"pk": pk}))
