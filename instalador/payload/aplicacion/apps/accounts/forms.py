
from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm

from .models import (
    CompanyMembership,
    CompanyGroup,
)


User = get_user_model()


class AccountUserCreationForm(UserCreationForm):
    """
    Formulario para crear usuarios del ERP y asignarles
    uno o varios grupos de la empresa activa.
    """

    first_name = forms.CharField(
        label="Nombre",
        max_length=150,
        required=True,
    )

    last_name = forms.CharField(
        label="Apellidos",
        max_length=150,
        required=False,
    )

    email = forms.EmailField(
        label="Correo electrónico",
        required=True,
    )

    groups = forms.ModelMultipleChoiceField(
        label="Grupos de la empresa",
        queryset=CompanyGroup.objects.none(),
        required=True,
        widget=forms.CheckboxSelectMultiple,
        help_text="Selecciona al menos un grupo para este usuario.",
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = (
            "username",
            "first_name",
            "last_name",
            "email",
        )

    def __init__(self, *args, **kwargs):
        self.company = kwargs.pop("company", None)
        super().__init__(*args, **kwargs)

        self.fields["username"].label = "Nombre de usuario"
        self.fields["password1"].label = "Contraseña"
        self.fields["password2"].label = "Repetir contraseña"

        if self.company:
            self.fields["groups"].queryset = (
                CompanyGroup.objects
                .filter(
                    company=self.company,
                    active=True,
                )
                .order_by("name")
            )

        for name, field in self.fields.items():
            if name != "groups":
                field.widget.attrs.update({
                    "class": "form-control",
                })

    def clean_groups(self):
        groups = self.cleaned_data.get("groups")

        if not groups or groups.count() == 0:
            raise forms.ValidationError(
                "Debes asignar al menos un grupo al usuario."
            )

        if self.company and groups.exclude(
            company=self.company,
            active=True,
        ).exists():
            raise forms.ValidationError(
                "Todos los grupos deben pertenecer a la empresa activa."
            )

        return groups


class AccountUserUpdateForm(forms.ModelForm):
    """
    Formulario para modificar los datos personales del usuario
    y sus grupos en la empresa activa.
    """

    groups = forms.ModelMultipleChoiceField(
        label="Grupos de la empresa",
        queryset=CompanyGroup.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text=(
            "Puedes asignar varios grupos. Debe quedar al menos "
            "un grupo activo asignado al usuario."
        ),
    )

    class Meta:
        model = User
        fields = (
            "username",
            "first_name",
            "last_name",
            "email",
        )

        labels = {
            "username": "Nombre de usuario",
            "first_name": "Nombre",
            "last_name": "Apellidos",
            "email": "Correo electrónico",
        }

        widgets = {
            "username": forms.TextInput(
                attrs={"class": "form-control"}
            ),
            "first_name": forms.TextInput(
                attrs={"class": "form-control"}
            ),
            "last_name": forms.TextInput(
                attrs={"class": "form-control"}
            ),
            "email": forms.EmailInput(
                attrs={"class": "form-control"}
            ),
        }

    def __init__(self, *args, **kwargs):
        self.company = kwargs.pop("company", None)
        self.membership = kwargs.pop("membership", None)

        super().__init__(*args, **kwargs)

        if self.company:
            self.fields["groups"].queryset = (
                CompanyGroup.objects
                .filter(
                    company=self.company,
                    active=True,
                )
                .order_by("name")
            )

        if self.membership:
            self.fields["groups"].initial = (
                CompanyGroup.objects
                .filter(
                    membership_assignments__membership=self.membership,
                    company=self.company,
                    active=True,
                )
                .distinct()
            )

    def clean_groups(self):
        groups = self.cleaned_data.get("groups")

        if self.company and groups.exclude(
            company=self.company,
            active=True,
        ).exists():
            raise forms.ValidationError(
                "Todos los grupos deben pertenecer a la empresa activa."
            )

        # Si el usuario no tiene grupos seleccionados, se permite
        # guardar únicamente cuando ya conserva el grupo administrador.
        if not groups or groups.count() == 0:
            has_admin_group = False

            if self.membership:
                has_admin_group = (
                    self.membership.group_assignments
                    .filter(
                        group__company=self.company,
                        group__code="admin",
                        group__active=True,
                    )
                    .exists()
                )

            if not has_admin_group:
                raise forms.ValidationError(
                    "Debes dejar al usuario con al menos un grupo activo."
                )

        return groups


class CompanyMembershipForm(forms.ModelForm):
    """
    Formulario compatible con el sistema transitorio de roles.

    Los grupos y sus permisos se gestionan desde el formulario
    de edición del usuario.
    """

    class Meta:
        model = CompanyMembership
        fields = (
            "role",
            "active",
        )

        labels = {
            "role": "Rol en la empresa",
            "active": "Membresía activa",
        }

        widgets = {
            "role": forms.Select(
                attrs={"class": "form-select"}
            ),
            "active": forms.CheckboxInput(
                attrs={"class": "form-check-input"}
            ),
        }


class CompanyGroupForm(forms.ModelForm):
    """
    Formulario para crear y editar grupos de una empresa.

    El código interno y la condición de grupo inicial del ERP
    no se modifican desde este formulario.
    """

    class Meta:
        model = CompanyGroup
        fields = (
            "name",
            "description",
        )

        labels = {
            "name": "Nombre del grupo",
            "description": "Descripción",
        }

        widgets = {
            "name": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Ejemplo: Responsable de almacén",
                }
            ),
            "description": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 3,
                    "placeholder": "Describe la función de este grupo.",
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        self.company = kwargs.pop("company", None)
        super().__init__(*args, **kwargs)

    def clean_name(self):
        name = self.cleaned_data["name"].strip()

        if not name:
            raise forms.ValidationError(
                "Debes indicar un nombre para el grupo."
            )

        if self.company:
            groups = CompanyGroup.objects.filter(
                company=self.company,
                name__iexact=name,
            )

            if self.instance.pk:
                groups = groups.exclude(pk=self.instance.pk)

            if groups.exists():
                raise forms.ValidationError(
                    "Ya existe un grupo con ese nombre en esta empresa."
                )

        return name
