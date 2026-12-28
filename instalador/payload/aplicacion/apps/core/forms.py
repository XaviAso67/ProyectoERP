
from django import forms
from django.contrib.auth import get_user_model

from apps.accounts.models import Company


class BootstrapFormMixin:
    """
    Añade las clases de Bootstrap a los campos del formulario.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for field in self.fields.values():
            css_class = "form-control"

            if isinstance(field.widget, forms.CheckboxInput):
                css_class = "form-check-input"

            field.widget.attrs["class"] = (
                field.widget.attrs.get("class", "") + " " + css_class
            ).strip()


class InitialAdminForm(BootstrapFormMixin, forms.Form):

    username = forms.CharField(
        label="Nombre de usuario",
        max_length=150,
        widget=forms.TextInput(attrs={
            "autocomplete": "username",
            "placeholder": "Administrador",
        }),
    )

    email = forms.EmailField(
        label="Correo electrónico",
        required=False,
        widget=forms.EmailInput(attrs={
            "autocomplete": "email",
        }),
    )

    first_name = forms.CharField(
        label="Nombre",
        max_length=150,
        required=False,
    )

    last_name = forms.CharField(
        label="Apellidos",
        max_length=150,
        required=False,
    )

    password1 = forms.CharField(
        label="Contraseña",
        widget=forms.PasswordInput(attrs={
            "autocomplete": "new-password",
        }),
    )

    password2 = forms.CharField(
        label="Repetir contraseña",
        widget=forms.PasswordInput(attrs={
            "autocomplete": "new-password",
        }),
    )

    def clean_username(self):
        username = self.cleaned_data["username"].strip()

        User = get_user_model()

        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError(
                "Este nombre de usuario ya está registrado."
            )

        return username

    def clean(self):
        cleaned_data = super().clean()

        password1 = cleaned_data.get("password1")
        password2 = cleaned_data.get("password2")

        if password1 and password2 and password1 != password2:
            self.add_error(
                "password2",
                "Las contraseñas no coinciden."
            )

        return cleaned_data


class InstallationForm(BootstrapFormMixin, forms.Form):

    installation_name = forms.CharField(
        label="Nombre de la instalación",
        max_length=180,
        initial="MiProyecto ERP",
    )

    country = forms.CharField(
        label="País",
        max_length=2,
        initial="ES",
        help_text="Código ISO de dos letras.",
    )

    currency = forms.CharField(
        label="Moneda",
        max_length=3,
        initial="EUR",
        help_text="Código ISO de tres letras.",
    )

    language = forms.CharField(
        label="Idioma",
        max_length=5,
        initial="es",
    )

    timezone = forms.CharField(
        label="Zona horaria",
        max_length=50,
        initial="Europe/Madrid",
    )


class FirstCompanyForm(BootstrapFormMixin, forms.ModelForm):

    class Meta:
        model = Company

        fields = [
            "name",
            "legal_name",
            "tax_id",
            "address",
            "postal_code",
            "city",
            "province",
            "country",
            "email",
            "phone",
            "website",
            "logo",
            "currency",
            "language",
            "timezone",
            "fiscal_year_start_month",
        ]

        labels = {
            "name": "Nombre comercial",
            "legal_name": "Razón social",
            "tax_id": "NIF / CIF",
            "address": "Dirección",
            "postal_code": "Código postal",
            "city": "Población",
            "province": "Provincia",
            "country": "País",
            "email": "Correo electrónico",
            "phone": "Teléfono",
            "website": "Página web",
            "logo": "Logotipo",
            "currency": "Moneda",
            "language": "Idioma",
            "timezone": "Zona horaria",
            "fiscal_year_start_month": "Mes de inicio del ejercicio fiscal",
        }

        widgets = {
            "name": forms.TextInput(attrs={
                "placeholder": "Mi empresa",
            }),
            "country": forms.TextInput(attrs={
                "placeholder": "ES",
            }),
            "currency": forms.TextInput(attrs={
                "placeholder": "EUR",
            }),
            "language": forms.TextInput(attrs={
                "placeholder": "es",
            }),
            "timezone": forms.TextInput(attrs={
                "placeholder": "Europe/Madrid",
            }),
            "logo": forms.ClearableFileInput(),
        }
