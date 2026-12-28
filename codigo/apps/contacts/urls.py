
from django.urls import path

from . import views


urlpatterns = [
    # Contactos
    path("", views.contact_list, name="contact_list"),
    path("nuevo/", views.contact_create, name="contact_create"),
    path(
        "<int:contact_id>/",
        views.contact_detail,
        name="contact_detail",
    ),
    path(
        "<int:contact_id>/editar/",
        views.contact_edit,
        name="contact_edit",
    ),
    path(
        "<int:contact_id>/estado/",
        views.contact_toggle_active,
        name="contact_toggle_active",
    ),

    # Personas de contacto
    path(
        "<int:contact_id>/personas/nueva/",
        views.contact_person_create,
        name="contact_person_create",
    ),
    path(
        "<int:contact_id>/personas/<int:person_id>/editar/",
        views.contact_person_edit,
        name="contact_person_edit",
    ),
    path(
        "<int:contact_id>/personas/<int:person_id>/estado/",
        views.contact_person_toggle_active,
        name="contact_person_toggle_active",
    ),

    # Condiciones de pago
    path(
        "condiciones-pago/",
        views.payment_term_list,
        name="payment_term_list",
    ),
    path(
        "condiciones-pago/nueva/",
        views.payment_term_create,
        name="payment_term_create",
    ),
    path(
        "condiciones-pago/<int:term_id>/",
        views.payment_term_detail,
        name="payment_term_detail",
    ),
    path(
        "condiciones-pago/<int:term_id>/editar/",
        views.payment_term_edit,
        name="payment_term_edit",
    ),
    path(
        "condiciones-pago/<int:term_id>/estado/",
        views.payment_term_toggle_active,
        name="payment_term_toggle_active",
    ),
]
