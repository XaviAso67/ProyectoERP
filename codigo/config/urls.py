
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from apps.core import views as core_views
from apps.core.media import serve_media


urlpatterns = [

    # Administración Django.
    path(
        "admin/",
        admin.site.urls
    ),

    # Archivos multimedia.
    path(
        "media/<path:path>",
        serve_media,
        name="serve_media",
    ),

    # Asistente de instalación inicial.
    path(
        "instalacion/",
        core_views.installation_setup,
        name="installation_setup",
    ),

    # Autenticación.
    path(
        "login/",
        auth_views.LoginView.as_view(
            template_name="registration/login.html"
        ),
        name="login",
    ),

    path(
        "logout/",
        auth_views.LogoutView.as_view(),
        name="logout",
    ),

    # Creación de la primera empresa durante la instalación.
    path(
        "instalacion/primera-empresa/",
        core_views.first_company,
        name="first_company",
    ),

    # Creación de empresas adicionales.
    path(
        "empresas/nueva/",
        core_views.company_create,
        name="company_create",
    ),

    # Panel principal.
    path(
        "",
        core_views.dashboard,
        name="dashboard",
    ),

    # Empresas y usuarios: compatibilidad con rutas antiguas.
    path(
        "empresas/",
        include("apps.accounts.urls"),
    ),

    # Empresas, usuarios, grupos y permisos con namespace.
    path(
        "empresas/",
        include(
            ("apps.accounts.urls", "accounts"),
            namespace="accounts",
        ),
    ),

    # Acceso directo a la gestión de cuentas.
    path(
        "cuentas/",
        include(
            ("apps.accounts.urls", "accounts"),
            namespace="accounts_management",
        ),
    ),

    # Contactos.
    path(
        "contactos/",
        include("apps.contacts.urls"),
    ),

    # Catálogo de productos.
    path(
        "productos/",
        include("apps.catalog.urls"),
    ),

    # Compras.
    path(
        "compras/",
        include("apps.purchases.urls"),
    ),

    # Ventas.
    path(
        "ventas/",
        include("apps.sales.urls"),
    ),

    # Contabilidad.
    path(
        "contabilidad/",
        include("apps.accounting.urls"),
    ),

    # Tesorería: bancos y cajas.
    path(
        "tesoreria/",
        include(
            ("apps.treasury.urls", "treasury"),
            namespace="treasury",
        ),
    ),

    # Impresión y generación de documentos PDF.
    path(
        "documentos/",
        include("apps.documents.urls"),
    ),
]
