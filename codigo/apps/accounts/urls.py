
from django.urls import path

from . import views, group_views


urlpatterns = [
    # Empresas.
    path(
        "",
        views.company_list,
        name="company_list",
    ),
    path(
        "<int:company_id>/seleccionar/",
        views.company_select,
        name="company_select",
    ),
    path(
        "salir/",
        views.company_exit,
        name="company_exit",
    ),

    # Usuarios de la empresa activa.
    path(
        "usuarios/",
        views.user_list,
        name="user_list",
    ),
    path(
        "usuarios/nuevo/",
        views.user_create,
        name="user_create",
    ),
    path(
        "usuarios/<int:user_id>/",
        views.user_detail,
        name="user_detail",
    ),
    path(
        "usuarios/<int:user_id>/editar/",
        views.user_edit,
        name="user_edit",
    ),
    path(
        "usuarios/<int:user_id>/membresia/",
        views.user_membership_edit,
        name="user_membership_edit",
    ),
    path(
        "usuarios/<int:user_id>/activar-desactivar/",
        views.user_toggle_active,
        name="user_toggle_active",
    ),

    # Grupos y permisos de la empresa activa.
    path(
        "grupos/",
        group_views.group_list,
        name="group_list",
    ),
    path(
        "grupos/nuevo/",
        group_views.group_create,
        name="group_create",
    ),
    path(
        "grupos/<int:group_id>/editar/",
        group_views.group_edit,
        name="group_edit",
    ),
    path(
        "grupos/<int:group_id>/activar-desactivar/",
        group_views.group_toggle_active,
        name="group_toggle_active",
    ),
]
