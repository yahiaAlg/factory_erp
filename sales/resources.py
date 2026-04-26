"""
Sales import-export resources.
"""

from import_export import resources
from .models import ClientDeliveryNote, ClientInvoice


class ClientDeliveryNoteResource(resources.ModelResource):
    class Meta:
        model = ClientDeliveryNote
        fields = ('id', 'note_number', 'client', 'delivery_date', 'status', 'total_value', 'is_return')


class ClientInvoiceResource(resources.ModelResource):
    class Meta:
        model = ClientInvoice
        fields = ('id', 'invoice_number', 'client', 'invoice_date', 'due_date',
                  'subtotal', 'tax_amount', 'total_amount_due', 'balance_due', 'status')
