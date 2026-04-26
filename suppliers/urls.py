"""suppliers/urls.py"""

from django.urls import path
from . import views

app_name = "suppliers"

urlpatterns = [
    # Suppliers
    path("", views.supplier_list, name="supplier_list"),
    path("create/", views.supplier_create, name="supplier_create"),
    path("<int:pk>/", views.supplier_detail, name="supplier_detail"),
    path("<int:pk>/edit/", views.supplier_edit, name="supplier_edit"),
    path("<int:pk>/toggle/", views.supplier_toggle_status, name="supplier_toggle"),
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
        "delivery-notes/<int:pk>/validate/",
        views.delivery_note_validate,
        name="delivery_note_validate",
    ),
    path(
        "delivery-notes/<int:pk>/cancel/",
        views.delivery_note_cancel,
        name="delivery_note_cancel",
    ),
    path(
        "delivery-notes/<int:note_pk>/attach/",
        views.attachment_upload,
        name="attachment_upload",
    ),
    # Invoices
    path("invoices/", views.invoice_list, name="invoice_list"),
    path("invoices/create/", views.invoice_create, name="invoice_create"),
    path("invoices/<int:pk>/", views.invoice_detail, name="invoice_detail"),
    path("invoices/<int:pk>/issue/", views.invoice_issue, name="invoice_issue"),
    path("invoices/<int:pk>/cancel/", views.invoice_cancel, name="invoice_cancel"),
    # Mode 1 Payments
    path("payments/", views.payment_list, name="payment_list"),
    path("payments/create/", views.payment_create, name="payment_create"),
    path("payments/<int:pk>/", views.payment_detail, name="payment_detail"),
    path("payments/<int:pk>/apply/", views.payment_apply, name="payment_apply"),
    path("payments/<int:pk>/cancel/", views.payment_cancel, name="payment_cancel"),
    # Mode 2 FIFO Settlements
    path("settlements/", views.settlement_list, name="settlement_list"),
    path("settlements/create/", views.settlement_create, name="settlement_create"),
    path("settlements/<int:pk>/", views.settlement_detail, name="settlement_detail"),
    path(
        "settlements/<int:pk>/apply/", views.settlement_apply, name="settlement_apply"
    ),
    path(
        "settlements/<int:pk>/cancel/",
        views.settlement_cancel,
        name="settlement_cancel",
    ),
    # Receipts + attachments
    path("receipts/<int:pk>/", views.receipt_detail, name="receipt_detail"),
    path(
        "attachments/<int:pk>/delete/",
        views.attachment_delete,
        name="attachment_delete",
    ),
]
