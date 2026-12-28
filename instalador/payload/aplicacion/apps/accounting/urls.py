
from django.urls import path
from . import views

app_name = "accounting"

urlpatterns = [
    path("", views.index, name="index"),
    path("nuevo/", views.create, name="create"),

    path("<int:entry_id>/", views.detail, name="detail"),
    path("<int:entry_id>/editar/", views.edit, name="edit"),
    path("<int:entry_id>/eliminar/", views.delete, name="delete"),
    path("<int:entry_id>/contabilizar/", views.post, name="post"),
    path("<int:entry_id>/revertir/", views.reverse, name="reverse"),

    path("plan-contable/", views.account_plan, name="account_plan"),
    path("libro-mayor/", views.general_ledger, name="general_ledger"),
    path(
        "balance-sumas-saldos/",
        views.trial_balance,
        name="trial_balance",
    ),
]
