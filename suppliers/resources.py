"""
Suppliers import-export resources.
"""

from import_export import resources
from .models import Supplier, SupplierDeliveryNote, SupplierInvoice


class SupplierResource(resources.ModelResource):
    class Meta:
        model = Supplier
        fields = ('id', 'name', 'code', 'contact_person', 'phone', 'email',
                  'address', 'tax_registration_number', 'payment_terms_days',
                  'currency', 'notes', 'status')


class SupplierDeliveryNoteResource(resources.ModelResource):
    class Meta:
        model = SupplierDeliveryNote
        fields = ('id', 'note_number', 'supplier', 'delivery_date', 'status', 'total_value', 'notes')


class SupplierInvoiceResource(resources.ModelResource):
    class Meta:
        model = SupplierInvoice
        fields = ('id', 'invoice_number', 'supplier', 'invoice_date', 'due_date',
                  'subtotal', 'tax_amount', 'total_amount', 'balance_due', 'status')
