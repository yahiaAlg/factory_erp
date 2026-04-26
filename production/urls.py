"""
Production URL patterns.
"""

from django.urls import path
from . import views

urlpatterns = [
    path('formulas/', views.formula_list, name='formula_list'),
    path('formulas/create/', views.formula_create, name='formula_create'),
    path('formulas/<int:pk>/', views.formula_detail, name='formula_detail'),
    path('formulas/<int:pk>/edit/', views.formula_edit, name='formula_edit'),
    path('formulas/<int:pk>/add-ingredient/', views.formula_add_ingredient, name='formula_add_ingredient'),

    path('orders/', views.production_order_list, name='production_order_list'),
    path('orders/create/', views.production_order_create, name='production_order_create'),
    path('orders/<int:pk>/', views.production_order_detail, name='production_order_detail'),
    path('orders/<int:pk>/edit/', views.production_order_edit, name='production_order_edit'),
    path('orders/<int:pk>/confirm/', views.production_order_confirm, name='production_order_confirm'),
    path('orders/<int:pk>/start/', views.production_order_start, name='production_order_start'),
    path('orders/<int:pk>/complete/', views.production_order_complete, name='production_order_complete'),
    path('orders/<int:pk>/partial-complete/', views.production_order_partial_complete, name='production_order_partial_complete'),
    path('orders/<int:pk>/cancel/', views.production_order_cancel, name='production_order_cancel'),

    path('api/material-availability/', views.material_availability_api, name='material_availability_api'),
]
