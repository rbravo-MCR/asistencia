from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import CreateView, ListView, UpdateView

from .forms import PositionForm
from .models import Position

class SecurePositionMixin(LoginRequiredMixin, PermissionRequiredMixin):
    login_url = "login"

class PositionListView(SecurePositionMixin, ListView):
    permission_required = 'positions.view_position'
    model = Position
    template_name = 'positions/list.html'
    context_object_name = 'positions'
    paginate_by = 12

    def get_queryset(self):
        qs = Position.objects.all().order_by('name')
        self.search = self.request.GET.get('q', '').strip()[:90]
        self.status = self.request.GET.get('status', '')
        if self.search:
            qs = qs.filter(name__icontains=self.search)
        if self.status in {'active', 'inactive'}:
            qs = qs.filter(is_active=self.status == 'active')
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(search=self.search, status=self.status,
                   can_add=self.request.user.has_perm('positions.add_position'),
                   can_change=self.request.user.has_perm('positions.change_position'))
        return ctx

    def render_to_response(self, context, **response_kwargs):
        if self.request.htmx and not self.request.htmx.history_restore_request:
            return render(self.request, 'positions/_results.html', context, **response_kwargs)
        return super().render_to_response(context, **response_kwargs)

class PositionCreateView(SecurePositionMixin, CreateView):
    permission_required = 'positions.add_position'
    model = Position
    form_class = PositionForm
    template_name = 'positions/form.html'
    success_url = reverse_lazy('positions:list')

    def form_valid(self, form):
        try:
            with transaction.atomic():
                response = super().form_valid(form)
        except IntegrityError:
            form.add_error('name', 'Ya existe un puesto con ese nombre.')
            return self.form_invalid(form)
        messages.success(self.request, 'Puesto creado correctamente.')
        return response

class PositionUpdateView(SecurePositionMixin, UpdateView):
    permission_required = 'positions.change_position'
    model = Position
    form_class = PositionForm
    template_name = 'positions/form.html'
    success_url = reverse_lazy('positions:list')

    def form_valid(self, form):
        try:
            with transaction.atomic():
                response = super().form_valid(form)
        except IntegrityError:
            form.add_error('name', 'Ya existe un puesto con ese nombre.')
            return self.form_invalid(form)
        messages.success(self.request, 'Puesto actualizado correctamente.')
        return response

class PositionToggleView(SecurePositionMixin, View):
    permission_required = 'positions.change_position'
    http_method_names = ['post', 'options']

    def post(self, request, pk):
        with transaction.atomic():
            position = get_object_or_404(Position.objects.select_for_update(), pk=pk)
            position.is_active = not position.is_active
            position.save(update_fields=['is_active', 'updated_at'])
        messages.success(request, 'Puesto activado correctamente.' if position.is_active else 'Puesto desactivado correctamente.')
        return redirect('positions:list')
