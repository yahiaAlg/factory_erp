"""inventory/urls.py"""

from django.urls import path
from . import views

app_name = "inventory"

urlpatterns = [
    # Raw Materials
    path("raw-materials/", views.raw_material_list, name="raw_material_list"),
    path(
        "raw-materials/create/", views.raw_material_create, name="raw_material_create"
    ),
    path(
        "raw-materials/<int:pk>/", views.raw_material_detail, name="raw_material_detail"
    ),
    path(
        "raw-materials/<int:pk>/edit/",
        views.raw_material_edit,
        name="raw_material_edit",
    ),
    # Finished Products
    path(
        "finished-products/", views.finished_product_list, name="finished_product_list"
    ),
    path(
        "finished-products/create/",
        views.finished_product_create,
        name="finished_product_create",
    ),
    path(
        "finished-products/<int:pk>/",
        views.finished_product_detail,
        name="finished_product_detail",
    ),
    path(
        "finished-products/<int:pk>/edit/",
        views.finished_product_edit,
        name="finished_product_edit",
    ),
    # Stock Adjustments
    path("adjustments/", views.adjustment_list, name="adjustment_list"),
    path("adjustments/create/", views.adjustment_create, name="adjustment_create"),
    path("adjustments/<int:pk>/", views.adjustment_detail, name="adjustment_detail"),
    path(
        "adjustments/<int:pk>/approve/",
        views.adjustment_approve,
        name="adjustment_approve",
    ),
    path(
        "adjustments/<int:pk>/reject/",
        views.adjustment_reject,
        name="adjustment_reject",
    ),
]
