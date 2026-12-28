
from django.urls import path

from . import accounting_views, views

app_name = "purchases"

urlpatterns = [
    path("", views.index, name="index"),
    path("nuevo/<str:document_type>/", views.create, name="create"),
    path(
        "<int:document_id>/",
        views.detail,
        name="detail",
    ),
    path(
        "<int:document_id>/convertir/<str:target_type>/",
        views.convert,
        name="convert",
    ),
    path(
        "<int:document_id>/estado/<str:new_status>/",
        views.change_status,
        name="change_status",
    ),
    path(
        "<int:document_id>/contabilizar/",
        accounting_views.post_bill,
        name="post_bill",
    ),
]
