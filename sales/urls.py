"""sales/urls.py"""

from django.urls import path
from . import views

app_name = "sales"

urlpatterns = [
    # Delivery Notes
    path("delivery-notes/", views.delivery_note_list, name="delivery_note_list"),
    path(
        "delivery-notes/create/",
        views.delivery_note_create,
        name="delivery_note_create",
    ),
    path(
        "delivery-notes/<int:pk>/",
        views.delivery_note_detail,
        name="delivery_note_detail",
    ),
    path(
        "delivery-notes/<int:pk>/edit/",
        views.delivery_note_edit,
        name="delivery_note_edit",
    ),
    path(
        "delivery-notes/<int:pk>/confirm/",
        views.delivery_note_confirm,
        name="delivery_note_confirm",
    ),
    path(
        "delivery-notes/<int:pk>/dispatch/",
        views.delivery_note_dispatch,
        name="delivery_note_dispatch",
    ),
    path(
        "delivery-notes/<int:pk>/deliver/",
        views.delivery_note_deliver,
        name="delivery_note_deliver",
    ),
    path(
        "delivery-notes/<int:pk>/cancel/",
        views.delivery_note_cancel,
        name="delivery_note_cancel",
    ),
    # Invoices
    path("invoices/", views.invoice_list, name="invoice_list"),
    path("invoices/create/", views.invoice_create, name="invoice_create"),
    path("invoices/<int:pk>/", views.invoice_detail, name="invoice_detail"),
    path("invoices/<int:pk>/issue/", views.invoice_issue, name="invoice_issue"),
    path("invoices/<int:pk>/cancel/", views.invoice_cancel, name="invoice_cancel"),
    # Payments
    path("payments/", views.payment_list, name="payment_list"),
    path("payments/create/", views.payment_create, name="payment_create"),
    path("payments/<int:pk>/", views.payment_detail, name="payment_detail"),
    path("payments/<int:pk>/apply/", views.payment_apply, name="payment_apply"),
    path("payments/<int:pk>/cancel/", views.payment_cancel, name="payment_cancel"),
    # Receipts
    path("receipts/<int:pk>/", views.receipt_detail, name="receipt_detail"),
]
