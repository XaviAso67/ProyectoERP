
from django.urls import path

from . import views


app_name = "documents"


urlpatterns = [
    # Gestión de plantillas
    path(
        "plantillas/",
        views.template_list,
        name="template_list",
    ),
    path(
        "plantillas/nueva/",
        views.template_create,
        name="template_create",
    ),
    path(
        "plantillas/<int:template_id>/editar/",
        views.template_edit,
        name="template_edit",
    ),
    path(
        "plantillas/<int:template_id>/duplicar/",
        views.template_duplicate,
        name="template_duplicate",
    ),
    path(
        "plantillas/<int:template_id>/predeterminada/",
        views.template_set_default,
        name="template_set_default",
    ),
    path(
        "plantillas/<int:template_id>/activar/",
        views.template_toggle_active,
        name="template_toggle_active",
    ),
    path(
        "plantillas/<int:template_id>/eliminar/",
        views.template_delete,
        name="template_delete",
    ),

    # Impresión y PDF de ventas
    path(
        "ventas/<int:document_id>/imprimir/",
        views.sales_document_print,
        name="sales_print",
    ),
    path(
        "ventas/<int:document_id>/pdf/",
        views.sales_document_pdf,
        name="sales_pdf",
    ),

    # Impresión y PDF de compras
    path(
        "compras/<int:document_id>/imprimir/",
        views.purchase_document_print,
        name="purchase_print",
    ),
    path(
        "compras/<int:document_id>/pdf/",
        views.purchase_document_pdf,
        name="purchase_pdf",
    ),
]
