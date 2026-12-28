
from django.urls import path

from . import views


app_name = "treasury"


urlpatterns = [
    # ========================================================
    # BANCOS
    # ========================================================
    path(
        "bancos/",
        views.bank_account_list,
        name="bank_account_list",
    ),
    path(
        "bancos/nuevo/",
        views.bank_account_create,
        name="bank_account_create",
    ),
    path(
        "bancos/<int:account_id>/",
        views.bank_account_detail,
        name="bank_account_detail",
    ),
    path(
        "bancos/<int:account_id>/editar/",
        views.bank_account_edit,
        name="bank_account_edit",
    ),
    path(
        "bancos/<int:account_id>/estado/",
        views.bank_account_toggle_active,
        name="bank_account_toggle_active",
    ),

    # ========================================================
    # CAJAS
    # ========================================================
    path(
        "cajas/",
        views.cash_register_list,
        name="cash_register_list",
    ),
    path(
        "cajas/nueva/",
        views.cash_register_create,
        name="cash_register_create",
    ),
    path(
        "cajas/<int:register_id>/",
        views.cash_register_detail,
        name="cash_register_detail",
    ),
    path(
        "cajas/<int:register_id>/editar/",
        views.cash_register_edit,
        name="cash_register_edit",
    ),
    path(
        "cajas/<int:register_id>/estado/",
        views.cash_register_toggle_active,
        name="cash_register_toggle_active",
    ),

    # ========================================================
    # VENCIMIENTOS DE CLIENTES
    # ========================================================
    path(
        "vencimientos/",
        views.sales_due_date_list,
        name="sales_due_date_list",
    ),

    # ========================================================
    # COBROS DE CLIENTES
    # ========================================================
    path(
        "cobros/",
        views.sales_payment_list,
        name="sales_payment_list",
    ),
    path(
        "cobros/nuevo/",
        views.sales_payment_create,
        name="sales_payment_create",
    ),
    path(
        "cobros/<int:payment_id>/",
        views.sales_payment_detail,
        name="sales_payment_detail",
    ),
    path(
        "cobros/<int:payment_id>/aplicar/",
        views.sales_payment_allocate,
        name="sales_payment_allocate",
    ),
    path(
        "cobros/<int:payment_id>/aplicacion/<int:allocation_id>/eliminar/",
        views.sales_payment_allocation_remove,
        name="sales_payment_allocation_remove",
    ),
    path(
        "cobros/<int:payment_id>/contabilizar/",
        views.sales_payment_post,
        name="sales_payment_post",
    ),
    path(
        "cobros/<int:payment_id>/aplicar-anticipo/",
        views.sales_payment_advance_apply,
        name="sales_payment_advance_apply",
    ),

    # ========================================================
    # PAGOS A PROVEEDORES
    # ========================================================
    path(
        "pagos/",
        views.purchase_payment_list,
        name="purchase_payment_list",
    ),
    path(
        "pagos/nuevo/",
        views.purchase_payment_create,
        name="purchase_payment_create",
    ),
    path(
        "pagos/<int:payment_id>/",
        views.purchase_payment_detail,
        name="purchase_payment_detail",
    ),
    path(
        "pagos/<int:payment_id>/aplicar/",
        views.purchase_payment_allocate,
        name="purchase_payment_allocate",
    ),
    path(
        "pagos/<int:payment_id>/aplicacion/<int:allocation_id>/eliminar/",
        views.purchase_payment_allocation_remove,
        name="purchase_payment_allocation_remove",
    ),
    path(
        "pagos/<int:payment_id>/contabilizar/",
        views.purchase_payment_post,
        name="purchase_payment_post",
    ),
    path(
        "pagos/<int:payment_id>/aplicar-anticipo/",
        views.purchase_payment_advance_apply,
        name="purchase_payment_advance_apply",
    ),
]
