"""production/urls.py"""

from django.urls import path
from . import views

app_name = "production"

urlpatterns = [
    # Formulas
    path("formulas/", views.formula_list, name="formula_list"),
    path("formulas/create/", views.formula_create, name="formula_create"),
    path("formulas/<int:pk>/", views.formula_detail, name="formula_detail"),
    path("formulas/<int:pk>/edit/", views.formula_edit, name="formula_edit"),
    # Production Orders
    path("orders/", views.order_list, name="order_list"),
    path("orders/create/", views.order_create, name="order_create"),
    path("orders/<int:pk>/", views.order_detail, name="order_detail"),
    path("orders/<int:pk>/confirm/", views.order_confirm, name="order_confirm"),
    path("orders/<int:pk>/start/", views.order_start, name="order_start"),
    path("orders/<int:pk>/complete/", views.order_complete, name="order_complete"),
    path(
        "orders/<int:pk>/partial/", views.order_partial_completion, name="order_partial"
    ),
    path("orders/<int:pk>/cancel/", views.order_cancel, name="order_cancel"),
]
