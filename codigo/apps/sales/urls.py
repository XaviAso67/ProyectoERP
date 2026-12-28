
from django.urls import path

from . import views
from . import accounting_views

app_name = "sales"

urlpatterns = [
    path("", views.index, name="index"),

    path(
        "nuevo/<str:document_type>/",
        views.create,
        name="create",
    ),

    path(
        "<int:document_id>/",
        views.detail,
        name="detail",
    ),

    path(
        "<int:document_id>/estado/",
        views.change_status,
        name="change_status",
    ),

    path(
        "<int:document_id>/convertir/",
        views.convert,
        name="convert",
    ),

    path(
        "<int:document_id>/condicion-pago/",
        views.change_payment_term,
        name="change_payment_term",
    ),

    path(
        "<int:document_id>/contabilizar/",
        accounting_views.post_invoice,
        name="post_invoice",
    ),
]
