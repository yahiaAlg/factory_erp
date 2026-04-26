"""
Suppliers URL patterns.
"""

from django.urls import path
from . import views

urlpatterns = [
    path('', views.supplier_list, name='supplier_list'),
    path('create/', views.supplier_create, name='supplier_create'),
    path('<int:pk>/', views.supplier_detail, name='supplier_detail'),
    path('<int:pk>/edit/', views.supplier_edit, name='supplier_edit'),

    # Delivery Notes
    path('delivery-notes/', views.supplier_delivery_note_list, name='supplier_delivery_note_list'),
    path('delivery-notes/create/', views.supplier_delivery_note_create, name='supplier_delivery_note_create'),
    path('delivery-notes/<int:pk>/', views.supplier_delivery_note_detail, name='supplier_delivery_note_detail'),
    path('delivery-notes/<int:pk>/edit/', views.supplier_delivery_note_edit, name='supplier_delivery_note_edit'),
    path('delivery-notes/<int:pk>/validate/', views.supplier_delivery_note_validate, name='supplier_delivery_note_validate'),
    path('delivery-notes/<int:pk>/cancel/', views.supplier_delivery_note_cancel, name='supplier_delivery_note_cancel'),
    path('delivery-notes/<int:pk>/add-line/', views.supplier_delivery_note_add_line, name='supplier_delivery_note_add_line'),
    path('delivery-notes/<int:pk>/attach/', views.supplier_delivery_note_attach, name='supplier_delivery_note_attach'),

    # Invoices
    path('invoices/', views.supplier_invoice_list, name='supplier_invoice_list'),
    path('invoices/create/', views.supplier_invoice_create, name='supplier_invoice_create'),
    path('invoices/<int:pk>/', views.supplier_invoice_detail, name='supplier_invoice_detail'),

    # Payments
    path('invoices/<int:invoice_pk>/pay/', views.supplier_payment_create, name='supplier_payment_create'),

    # FIFO Settlement
    path('<int:supplier_pk>/settle/', views.supplier_settlement_create, name='supplier_settlement_create'),
    path('<int:supplier_pk>/settle/preview/', views.supplier_settlement_preview_api, name='supplier_settlement_preview_api'),
    path('settlements/<int:pk>/cancel/', views.supplier_settlement_cancel, name='supplier_settlement_cancel'),

    # Receipts
    path('receipts/<int:pk>/print/', views.purchase_receipt_print, name='purchase_receipt_print'),
]
