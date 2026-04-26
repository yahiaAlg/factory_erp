"""
Inventory URL patterns.
"""

from django.urls import path
from . import views

urlpatterns = [
    # Raw Materials
    path('raw-materials/', views.raw_material_list, name='raw_material_list'),
    path('raw-materials/create/', views.raw_material_create, name='raw_material_create'),
    path('raw-materials/<int:pk>/edit/', views.raw_material_edit, name='raw_material_edit'),

    # Finished Products
    path('finished-products/', views.finished_product_list, name='finished_product_list'),
    path('finished-products/create/', views.finished_product_create, name='finished_product_create'),
    path('finished-products/<int:pk>/edit/', views.finished_product_edit, name='finished_product_edit'),

    # Stock Adjustments
    path('adjustments/', views.stock_adjustment_list, name='stock_adjustment_list'),
    path('adjustments/create/', views.stock_adjustment_create, name='stock_adjustment_create'),
    path('adjustments/<int:pk>/approve/', views.stock_adjustment_approve, name='stock_adjustment_approve'),
    path('adjustments/<int:pk>/reject/', views.stock_adjustment_reject, name='stock_adjustment_reject'),

    # Stock Movements
    path('movements/', views.stock_movement_list, name='stock_movement_list'),
    path('movements/raw/<int:pk>/', views.stock_movement_detail_raw, name='stock_movement_detail_raw'),
    path('movements/finished/<int:pk>/', views.stock_movement_detail_finished, name='stock_movement_detail_finished'),
]
