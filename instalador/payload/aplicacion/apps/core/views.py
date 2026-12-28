
from django.contrib import messages
from django.contrib.auth import login as auth_login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render

from apps.accounts.models import Company
from apps.accounts.company_services import create_company_with_initial_setup

from .forms import (
    InitialAdminForm,
    InstallationForm,
    FirstCompanyForm,
)
from .models import InstallationConfig
from .installation_services import create_initial_admin


def validation_error_messages(error):
    """
    Convierte los errores de validación en mensajes legibles.
    """
    if hasattr(error, "messages"):
        return " ".join(error.messages)

    return str(error)


def installation_setup(request):
    """
    Primera fase de instalación:

    - Configurar los datos globales.
    - Crear el primer administrador general.
    - Iniciar sesión.
    - Enviar al asistente de creación de empresa.
    """

    installation = InstallationConfig.objects.filter(pk=1).first()

    if installation is None:
        return HttpResponseForbidden(
            "No existe la configuración inicial. "
            "Comprueba que las migraciones están aplicadas."
        )

    if installation.setup_completed:
        if request.user.is_authenticated:
            return redirect("dashboard")

        return redirect("login")

    if Company.objects.exists():
        return HttpResponseForbidden(
            "Existe una empresa, pero la instalación no está "
            "marcada como completada. Se requiere una revisión."
        )

    from django.contrib.auth import get_user_model

    User = get_user_model()

    if User.objects.exists():

        if request.user.is_authenticated:
            if request.user.is_general_admin:
                return redirect("first_company")

            return HttpResponseForbidden(
                "No tienes permisos para completar la instalación."
            )

        return redirect("login")

    installation_form = InstallationForm(request.POST or None)
    admin_form = InitialAdminForm(request.POST or None)

    if request.method == "POST":

        if installation_form.is_valid() and admin_form.is_valid():

            try:
                result = create_initial_admin(
                    admin_data=admin_form.cleaned_data,
                    installation_data=installation_form.cleaned_data,
                )

                user = result["user"]
                auth_login(request, user)

                messages.success(
                    request,
                    "Administrador general creado correctamente. "
                    "Ahora configura tu primera empresa."
                )

                return redirect("first_company")

            except ValidationError as error:
                admin_form.add_error(
                    None,
                    validation_error_messages(error)
                )

    return render(
        request,
        "core/installation_setup.html",
        {
            "installation_form": installation_form,
            "admin_form": admin_form,
        },
    )


@login_required
def first_company(request):
    """
    Segunda fase de instalación: creación de la primera empresa.
    Esta vista solo se utiliza durante la instalación inicial.
    """

    installation = InstallationConfig.objects.filter(pk=1).first()

    if installation is None:
        return HttpResponseForbidden(
            "No existe la configuración de instalación."
        )

    if installation.setup_completed:
        return redirect("dashboard")

    if not request.user.is_general_admin:
        return HttpResponseForbidden(
            "Solo el administrador general puede crear la primera empresa."
        )

    if Company.objects.exists():
        return HttpResponseForbidden(
            "Ya existe una empresa. La instalación requiere revisión."
        )

    form = FirstCompanyForm(
        request.POST or None,
        request.FILES or None,
    )

    if request.method == "POST" and form.is_valid():

        try:
            with transaction.atomic():

                installation = (
                    InstallationConfig.objects
                    .select_for_update()
                    .get(pk=1)
                )

                if installation.setup_completed:
                    raise ValidationError(
                        "La instalación ya está completada."
                    )

                if Company.objects.exists():
                    raise ValidationError(
                        "Ya existe una empresa registrada."
                    )

                result = create_company_with_initial_setup(
                    user=request.user,
                    company_data=dict(form.cleaned_data),
                )

                company = result["company"]

                installation.setup_completed = True
                installation.save()

            request.session["active_company_id"] = company.pk

            messages.success(
                request,
                "La instalación de MiProyecto ERP ha finalizado "
                "correctamente. Tu empresa está preparada."
            )

            return redirect("dashboard")

        except ValidationError as error:
            form.add_error(
                None,
                validation_error_messages(error)
            )

    return render(
        request,
        "core/first_company.html",
        {
            "form": form,
            "installation": installation,
        },
    )


@login_required
def company_create(request):
    """
    Alta de empresas adicionales después de completar
    la instalación inicial.

    Solo puede acceder el administrador general.
    """

    if not request.user.is_general_admin:
        return HttpResponseForbidden(
            "Solo el administrador general puede crear empresas."
        )

    installation = InstallationConfig.objects.filter(pk=1).first()

    if installation is None or not installation.setup_completed:
        return redirect("first_company")

    form = FirstCompanyForm(
        request.POST or None,
        request.FILES or None,
    )

    if request.method == "POST" and form.is_valid():

        try:
            with transaction.atomic():

                result = create_company_with_initial_setup(
                    user=request.user,
                    company_data=dict(form.cleaned_data),
                )

                company = result["company"]

            # Entrar automáticamente en la empresa recién creada.
            request.session["active_company_id"] = company.pk

            messages.success(
                request,
                (
                    f"La empresa «{company.name}» se ha creado "
                    "correctamente. Su plan contable, diarios "
                    "y series ya están preparados."
                ),
            )

            return redirect("dashboard")

        except ValidationError as error:
            form.add_error(
                None,
                validation_error_messages(error)
            )

    return render(
        request,
        "core/company_create.html",
        {
            "form": form,
        },
    )


@login_required
def dashboard(request):
    return render(
        request,
        "core/dashboard.html",
    )
