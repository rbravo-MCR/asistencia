from django import forms
from django.core.exceptions import ValidationError
from .models import Position

class PositionForm(forms.ModelForm):
    class Meta:
        model = Position
        fields = ('name', 'description', 'is_active')
        widgets = {
            'name': forms.TextInput(attrs={'class': 'pos-input', 'placeholder': 'Ej. Desarrollador', 'maxlength': 90, 'autofocus': True}),
            'description': forms.Textarea(attrs={'class': 'pos-input', 'rows': 3, 'maxlength': 240, 'placeholder': 'Descripción opcional del puesto'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'pos-checkbox'}),
        }

    def clean_name(self):
        name = ' '.join(self.cleaned_data['name'].split())
        if len(name) < 2:
            raise ValidationError('El puesto debe tener al menos dos caracteres.')
        existing = Position.objects.filter(name__iexact=name)
        if self.instance.pk:
            existing = existing.exclude(pk=self.instance.pk)
        if existing.exists():
            raise ValidationError('Ya existe un puesto con ese nombre.')
        return name
