
from django.urls import path

from . import views


urlpatterns = [
    path("", views.product_list, name="product_list"),
    path("nuevo/", views.product_create, name="product_create"),
    path("<int:product_id>/", views.product_detail, name="product_detail"),
    path(
        "<int:product_id>/editar/",
        views.product_edit,
        name="product_edit",
    ),
    path(
        "<int:product_id>/estado/",
        views.product_toggle_active,
        name="product_toggle_active",
    ),
]
