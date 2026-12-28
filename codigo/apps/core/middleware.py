
from django.conf import settings
from django.contrib.auth import get_user_model
from django.http import HttpResponseForbidden
from django.shortcuts import redirect
from django.urls import reverse

from apps.accounts.models import Company

from .models import InstallationConfig


class InstallationSetupMiddleware:
    """
    Controla el acceso al ERP durante la instalación inicial.

    Estados:

    1. Sin usuarios:
       Solo se permite el asistente inicial.

    2. Con administrador y sin empresa:
       Solo se permite el acceso al asistente de primera empresa,
       además del login y logout.

    3. Instalación completada:
       Acceso normal al ERP.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):

        path = request.path_info

        # No bloquear recursos estáticos ni multimedia.
        static_prefix = "/" + settings.STATIC_URL.lstrip("/")
        media_prefix = "/" + settings.MEDIA_URL.lstrip("/")

        if path.startswith(static_prefix):
            return self.get_response(request)

        if path.startswith(media_prefix):
            return self.get_response(request)

        if path in {"/favicon.ico", "/robots.txt"}:
            return self.get_response(request)

        installation = (
            InstallationConfig.objects
            .filter(pk=1)
            .first()
        )

        # La instalación ya está terminada.
        if installation and installation.setup_completed:
            return self.get_response(request)

        setup_path = reverse("installation_setup")
        login_path = reverse("login")
        logout_path = reverse("logout")
        first_company_path = reverse("first_company")

        User = get_user_model()

        users_exist = User.objects.exists()
        companies_exist = Company.objects.exists()

        # ----------------------------------------------------
        # ESTADO 1: TODAVÍA NO EXISTE NINGÚN USUARIO
        # ----------------------------------------------------

        if not users_exist:

            if path != setup_path:
                return redirect("installation_setup")

            return self.get_response(request)

        # ----------------------------------------------------
        # ESTADO 2: EXISTE ADMINISTRADOR, PERO NO EMPRESA
        # ----------------------------------------------------

        if not companies_exist:

            if request.user.is_authenticated:

                if not request.user.is_general_admin:
                    return HttpResponseForbidden(
                        "La instalación inicial todavía no ha finalizado."
                    )

                if path == logout_path:
                    return self.get_response(request)

                if path != first_company_path:
                    return redirect("first_company")

                return self.get_response(request)

            # Usuario sin autenticar.
            if path != login_path:
                return redirect("login")

            return self.get_response(request)

        # ----------------------------------------------------
        # ESTADO INCONSISTENTE
        # ----------------------------------------------------

        return HttpResponseForbidden(
            "La instalación tiene datos, pero no está marcada "
            "como completada. Se requiere revisión."
        )
