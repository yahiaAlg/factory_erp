"""
Clients import-export resources.
"""

from import_export import resources
from .models import Client


class ClientResource(resources.ModelResource):
    class Meta:
        model = Client
        fields = ('id', 'name', 'code', 'contact_person', 'phone', 'email',
                  'delivery_address', 'billing_address', 'tax_registration_number',
                  'payment_terms_days', 'credit_limit', 'currency', 'notes', 'status')
