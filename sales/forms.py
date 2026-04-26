"""
Sales forms.

Rule 1  — Cannot dispatch more than available finished product stock.
Rule 8  — Client delivery note must reference an active client.
Rule 9  — No zero-quantity lines on a client delivery note.
Rule 10 — Invoice can only be created from a Dispatched/Delivered delivery note.
Rule 11 — Invoice line quantity cannot exceed the delivered quantity.
Rule 12 — Cannot invoice a quantity that has already been invoiced.
Rule 13 — Paid invoices cannot be cancelled.
Rule 14 — Invoice due date is auto-calculated from client payment terms.
"""

from decimal import Decimal

from django import forms
from django.forms import inlineformset_factory

from clients.models import Client
from inventory.models import FinishedProduct
from .models import (
    ClientDeliveryNote,
    ClientDeliveryNoteLine,
    ClientInvoice,
    ClientInvoiceLine,
    ClientPayment,
)


# ── Client Delivery Note ──────────────────────────────────────────────────────


class ClientDeliveryNoteForm(forms.ModelForm):
    """
    Rule 8 — only active clients are selectable.
    """

    class Meta:
        model = ClientDeliveryNote
        fields = [
            "client",
            "delivery_date",
            "client_purchase_order",
            "is_return",
            "notes",
        ]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Rule 8
        self.fields["client"].queryset = Client.objects.filter(status="active")

    def clean_client(self):
        client = self.cleaned_data.get("client")
        # Rule 8 — guard if queryset bypassed
        if client and client.status != "active":
            raise forms.ValidationError(
                "The selected client is inactive. "
                "Delivery notes cannot be created for inactive clients."
            )
        return client


class ClientDeliveryNoteLineForm(forms.ModelForm):
    """
    Rule 1 — dispatch quantity must not exceed available stock.
    Rule 9 — quantity must be > 0.
    Checked in clean(); stock check is advisory at form level but the view
    must also re-check atomically before changing status to Dispatched.
    """

    class Meta:
        model = ClientDeliveryNoteLine
        fields = [
            "product",
            "description",
            "quantity",
            "unit_of_measure",
            "unit_price",
            "discount_amount",
            "batch_number",
            "notes",
        ]
        widgets = {"notes": forms.Textarea(attrs={"rows": 2})}

    def clean_quantity(self):
        qty = self.cleaned_data.get("quantity")
        # Rule 9
        if qty is not None and qty <= 0:
            raise forms.ValidationError(
                "Quantity must be greater than zero on every delivery note line."
            )
        return qty

    def clean_unit_price(self):
        price = self.cleaned_data.get("unit_price")
        if price is not None and price < 0:
            raise forms.ValidationError("Unit price cannot be negative.")
        return price

    def clean_discount_amount(self):
        disc = self.cleaned_data.get("discount_amount")
        if disc is not None and disc < 0:
            raise forms.ValidationError("Discount amount cannot be negative.")
        return disc

    def clean(self):
        cd = super().clean()
        product = cd.get("product")
        qty = cd.get("quantity")

        # Rule 1 — stock availability warning (hard block at dispatch in view)
        if product and qty:
            # For return notes the direction is reversed; skip the check.
            delivery_note = getattr(self, "delivery_note_instance", None)
            is_return = getattr(delivery_note, "is_return", False)
            if not is_return and qty > product.current_stock:
                raise forms.ValidationError(
                    f"Requested quantity ({qty}) exceeds available stock "
                    f"for {product.name} ({product.current_stock} "
                    f"{product.unit_of_measure} available)."
                )
        return cd


ClientDeliveryNoteLineFormSet = inlineformset_factory(
    ClientDeliveryNote,
    ClientDeliveryNoteLine,
    form=ClientDeliveryNoteLineForm,
    extra=1,
    min_num=1,
    validate_min=True,
    can_delete=True,
)


# ── Client Invoice ────────────────────────────────────────────────────────────


class ClientInvoiceForm(forms.ModelForm):
    """
    Rule 10 — linked delivery notes must be in Dispatched or Delivered status.
    Rule 14 — due date auto-populated from client payment terms; override is allowed
               but logged (logging handled in the view).
    """

    class Meta:
        model = ClientInvoice
        fields = [
            "invoice_number",
            "client",
            "invoice_date",
            "due_date",
            "delivery_notes",
            "tax_rate",
            "discount_total",
            "payment_instructions",
            "notes",
        ]
        widgets = {
            "payment_instructions": forms.Textarea(attrs={"rows": 2}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Rule 10 — only dispatched/delivered notes available to link
        from .models import ClientDeliveryNote as CDN

        self.fields["delivery_notes"].queryset = CDN.objects.filter(
            status__in=["dispatched", "delivered"]
        )

    def clean_tax_rate(self):
        rate = self.cleaned_data.get("tax_rate")
        if rate is not None and rate < 0:
            raise forms.ValidationError("Tax rate cannot be negative.")
        return rate

    def clean(self):
        cd = super().clean()
        invoice_date = cd.get("invoice_date")
        due_date = cd.get("due_date")
        client = cd.get("client")

        # Rule 14 — auto-calculate due date if not supplied
        if invoice_date and client and not due_date:
            from datetime import timedelta

            cd["due_date"] = invoice_date + timedelta(days=client.payment_terms_days)
        elif due_date and invoice_date and due_date < invoice_date:
            raise forms.ValidationError(
                "Due date cannot be earlier than the invoice date."
            )

        # Rule 10 — delivery notes must be dispatched/delivered
        notes = cd.get("delivery_notes", [])
        invalid = [
            dn.note_number
            for dn in notes
            if dn.status not in ("dispatched", "delivered")
        ]
        if invalid:
            raise forms.ValidationError(
                "The following delivery notes are not yet dispatched and cannot "
                "be invoiced: " + ", ".join(invalid)
            )
        return cd


class ClientInvoiceLineForm(forms.ModelForm):
    """
    Rule 11 — quantity cannot exceed the delivered (uninvoiced) quantity.
    Rule 12 — already-invoiced quantities are excluded.
    `delivery_note_line` is injected by the view when pre-filling from a DN.
    """

    class Meta:
        model = ClientInvoiceLine
        fields = [
            "product",
            "description",
            "quantity",
            "unit_of_measure",
            "unit_price",
            "discount_amount",
            "notes",
        ]
        widgets = {"notes": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        self.delivery_note_line = kwargs.pop("delivery_note_line", None)
        super().__init__(*args, **kwargs)

    def clean_quantity(self):
        qty = self.cleaned_data.get("quantity")
        if qty is not None and qty <= 0:
            raise forms.ValidationError(
                "Invoice line quantity must be greater than zero."
            )
        # Rules 11 & 12
        if self.delivery_note_line and qty is not None:
            remaining = self.delivery_note_line.remaining_to_invoice()
            if qty > remaining:
                raise forms.ValidationError(
                    f"Cannot invoice {qty} — only {remaining} units remain "
                    f"uninvoiced on this delivery note line."
                )
        return qty

    def clean_unit_price(self):
        price = self.cleaned_data.get("unit_price")
        if price is not None and price < 0:
            raise forms.ValidationError("Unit price cannot be negative.")
        return price


ClientInvoiceLineFormSet = inlineformset_factory(
    ClientInvoice,
    ClientInvoiceLine,
    form=ClientInvoiceLineForm,
    extra=1,
    min_num=1,
    validate_min=True,
    can_delete=True,
)


# ── Client Invoice Cancellation guard ─────────────────────────────────────────


class ClientInvoiceCancelForm(forms.Form):
    """
    Rule 13 — Paid invoices cannot be cancelled.
    Presented as a confirmation form; the view passes the invoice instance.
    """

    confirm = forms.BooleanField(
        label="I confirm that I want to cancel this invoice.",
        required=True,
    )

    def __init__(self, *args, invoice=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.invoice = invoice

    def clean(self):
        cd = super().clean()
        if self.invoice and self.invoice.status == "paid":
            raise forms.ValidationError(
                "Paid invoices cannot be cancelled. "
                "To correct a paid invoice, the Administrator must issue a credit note."
            )
        return cd


# ── Client Payment ────────────────────────────────────────────────────────────


class ClientPaymentForm(forms.ModelForm):
    """
    Overpayment guard — payment cannot exceed the invoice balance due.
    Receipt generation is handled by the signal (sales/signals.py).
    """

    class Meta:
        model = ClientPayment
        fields = [
            "invoice",
            "payment_date",
            "amount_paid",
            "payment_method",
            "reference",
            "notes",
            "proof_document",
        ]
        widgets = {"notes": forms.Textarea(attrs={"rows": 2})}

    def clean_amount_paid(self):
        amount = self.cleaned_data.get("amount_paid")
        if amount is not None and amount <= 0:
            raise forms.ValidationError("Payment amount must be greater than zero.")
        return amount

    def clean(self):
        cd = super().clean()
        invoice = cd.get("invoice")
        amount = cd.get("amount_paid")
        if invoice and amount:
            if amount > invoice.balance_due:
                raise forms.ValidationError(
                    f"Payment amount ({amount}) exceeds the outstanding balance "
                    f"({invoice.balance_due}) on this invoice. "
                    "Overpayment is not permitted."
                )
        return cd
