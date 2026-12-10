from django import forms

from apps.identity.passwords import PROVISIONAL_PASSWORD


class FirstPasswordForm(forms.Form):
    password = forms.CharField(
        label="Nueva contraseña",
        min_length=6,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password", "class": "form-input"}),
    )
    confirmation = forms.CharField(
        label="Confirmar nueva contraseña",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password", "class": "form-input"}),
    )

    def clean_password(self):
        password = self.cleaned_data["password"]
        if password == PROVISIONAL_PASSWORD:
            raise forms.ValidationError("Elige una contraseña distinta de la provisional.")
        return password

    def clean(self):
        cleaned = super().clean()
        if "password" in cleaned and cleaned["password"] != cleaned.get("confirmation"):
            self.add_error("confirmation", "Las contraseñas deben coincidir.")
        return cleaned
