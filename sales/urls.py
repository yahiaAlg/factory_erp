"""
Sales URL patterns.
"""

from django.urls import path
from . import views

urlpatterns = [
    # Delivery Notes
    path('delivery-notes/', views.client_delivery_note_list, name='client_delivery_note_list'),
    path('delivery-notes/create/', views.client_delivery_note_create, name='client_delivery_note_create'),
    path('delivery-notes/<int:pk>/', views.client_delivery_note_detail, name='client_delivery_note_detail'),
    path('delivery-notes/<int:pk>/edit/', views.client_delivery_note_edit, name='client_delivery_note_edit'),
    path('delivery-notes/<int:pk>/confirm/', views.client_delivery_note_confirm, name='client_delivery_note_confirm'),
    path('delivery-notes/<int:pk>/dispatch/', views.client_delivery_note_dispatch, name='client_delivery_note_dispatch'),
    path('delivery-notes/<int:pk>/deliver/', views.client_delivery_note_deliver, name='client_delivery_note_deliver'),
    path('delivery-notes/<int:pk>/cancel/', views.client_delivery_note_cancel, name='client_delivery_note_cancel'),
    path('delivery-notes/<int:pk>/add-line/', views.client_delivery_note_add_line, name='client_delivery_note_add_line'),

    # Invoices
    path('invoices/', views.client_invoice_list, name='client_invoice_list'),
    path('invoices/from-note/<int:note_pk>/', views.client_invoice_create_from_note, name='client_invoice_create_from_note'),
    path('invoices/<int:pk>/', views.client_invoice_detail, name='client_invoice_detail'),
    path('invoices/<int:pk>/issue/', views.client_invoice_issue, name='client_invoice_issue'),
    path('invoices/<int:pk>/cancel/', views.client_invoice_cancel, name='client_invoice_cancel'),
    path('invoices/<int:pk>/print/', views.client_invoice_print, name='client_invoice_print'),

    # Payments
    path('invoices/<int:invoice_pk>/pay/', views.client_payment_create, name='client_payment_create'),

    # Receipts
    path('receipts/<int:pk>/print/', views.sales_receipt_print, name='sales_receipt_print'),
]
