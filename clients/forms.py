"""
Clients forms.
Rule 8: Client must be active when referenced on a delivery note (enforced in
        ClientDeliveryNoteForm in sales/forms.py). This file covers CRUD only.
"""

from django import forms
from .models import Client


class ClientForm(forms.ModelForm):
    class Meta:
        model = Client
        fields = [
            "name",
            "code",
            "contact_person",
            "phone",
            "email",
            "delivery_address",
            "billing_address",
            "tax_registration_number",
            "payment_terms_days",
            "credit_limit",
            "currency",
            "notes",
            "status",
        ]
        widgets = {
            "delivery_address": forms.Textarea(attrs={"rows": 3}),
            "billing_address": forms.Textarea(attrs={"rows": 3}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def clean_payment_terms_days(self):
        v = self.cleaned_data["payment_terms_days"]
        if v < 0:
            raise forms.ValidationError("Payment terms cannot be negative.")
        return v

    def clean_credit_limit(self):
        v = self.cleaned_data.get("credit_limit")
        if v is not None and v < 0:
            raise forms.ValidationError("Credit limit cannot be negative.")
        return v
