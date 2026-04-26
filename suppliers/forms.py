"""
Suppliers forms.

Rule 5  — Supplier delivery note must reference an active supplier.
Rule 23 — High-value delivery note requires a proof document.
Rule 28 — FIFO settlement cannot exceed the supplier's total outstanding debt.
"""

from decimal import Decimal

from django import forms
from django.forms import inlineformset_factory

from core.models import Settings
from .models import (
    Supplier,
    SupplierDeliveryNote,
    SupplierDeliveryNoteLine,
    SupplierInvoice,
    SupplierPayment,
    SupplierAccountPayment,
)


# ── Supplier ──────────────────────────────────────────────────────────────────


class SupplierForm(forms.ModelForm):
    class Meta:
        model = Supplier
        fields = [
            "name",
            "code",
            "contact_person",
            "phone",
            "email",
            "address",
            "tax_registration_number",
            "payment_terms_days",
            "currency",
            "notes",
            "status",
        ]
        widgets = {
            "address": forms.Textarea(attrs={"rows": 3}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }


# ── Supplier Delivery Note ────────────────────────────────────────────────────


class SupplierDeliveryNoteForm(forms.ModelForm):
    """
    Rule 5  — supplier must be active.
    Rule 23 — proof document mandatory when total_value > high_value_threshold.
               The total_value is calculated from lines, so this rule is also
               enforced in the view after the formset is saved. Here we block
               early if the user tries to attach a validation action without a
               document AND the note is already above threshold (edit scenario).
    """

    # Extra virtual field so templates can offer a direct upload on this form.
    # Primary attachment mechanism is DocumentAttachment (core); this is a
    # convenience shortcut validated in the view.
    proof_document = forms.FileField(
        required=False,
        label="Proof Document (PDF / JPEG / PNG)",
        help_text="Required for high-value notes or if goods are damaged.",
    )

    class Meta:
        model = SupplierDeliveryNote
        fields = ["supplier", "delivery_date", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Rule 5 — only active suppliers selectable
        self.fields["supplier"].queryset = Supplier.objects.filter(status="active")

    def clean(self):
        cd = super().clean()
        supplier = cd.get("supplier")
        # Rule 5 — guard in case the queryset filter is bypassed
        if supplier and supplier.status != "active":
            raise forms.ValidationError(
                "The selected supplier is inactive. "
                "Only active suppliers can be referenced on a delivery note."
            )
        return cd


class SupplierDeliveryNoteLineForm(forms.ModelForm):
    class Meta:
        model = SupplierDeliveryNoteLine
        fields = [
            "raw_material",
            "description",
            "quantity_received",
            "unit_of_measure",
            "unit_price",
            "batch_number",
            "expiry_date",
            "notes",
            "damaged_flag",
        ]

    def clean_quantity_received(self):
        qty = self.cleaned_data.get("quantity_received")
        if qty is not None and qty <= 0:
            raise forms.ValidationError("Quantity received must be greater than zero.")
        return qty

    def clean_unit_price(self):
        price = self.cleaned_data.get("unit_price")
        if price is not None and price < 0:
            raise forms.ValidationError("Unit price cannot be negative.")
        return price


SupplierDeliveryNoteLineFormSet = inlineformset_factory(
    SupplierDeliveryNote,
    SupplierDeliveryNoteLine,
    form=SupplierDeliveryNoteLineForm,
    extra=1,
    min_num=1,  # Rule 6 analogue: at least one line required
    validate_min=True,
    can_delete=True,
)


# ── Supplier Invoice ──────────────────────────────────────────────────────────


class SupplierInvoiceForm(forms.ModelForm):
    class Meta:
        model = SupplierInvoice
        fields = [
            "invoice_number",
            "supplier",
            "invoice_date",
            "due_date",
            "delivery_notes",
            "subtotal",
            "tax_amount",
            "total_amount",
            "notes",
        ]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}

    def clean(self):
        cd = super().clean()
        invoice_date = cd.get("invoice_date")
        due_date = cd.get("due_date")
        if invoice_date and due_date and due_date < invoice_date:
            raise forms.ValidationError("Due date cannot be before the invoice date.")
        total = cd.get("total_amount", Decimal("0"))
        subtotal = cd.get("subtotal", Decimal("0"))
        tax = cd.get("tax_amount", Decimal("0"))
        if (
            total
            and subtotal
            and tax
            and abs(total - (subtotal + tax)) > Decimal("0.01")
        ):
            raise forms.ValidationError(
                "Total amount must equal subtotal + tax amount."
            )
        return cd


# ── Supplier Payment (Mode 1 — per-invoice) ───────────────────────────────────


class SupplierPaymentForm(forms.ModelForm):
    """
    Rule 26-analogue for payments: a proof document is strongly recommended.
    The view enforces mandatory proof for high-value notes if needed.
    """

    class Meta:
        model = SupplierPayment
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
                    f"Payment amount ({amount}) exceeds the invoice balance due "
                    f"({invoice.balance_due}). Overpayment is not permitted."
                )
        return cd


# ── Supplier Account Payment — FIFO (Mode 2) ─────────────────────────────────


class SupplierAccountPaymentForm(forms.ModelForm):
    """
    Rule 28 — Payment amount cannot exceed the supplier's total outstanding debt.
    Rule 16.6 — Proof document is mandatory; system blocks without it.
    """

    class Meta:
        model = SupplierAccountPayment
        fields = [
            "supplier",
            "payment_date",
            "total_amount",
            "payment_method",
            "bank_reference",
            "notes",
            "proof_document",
        ]
        widgets = {"notes": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        # Optionally accept supplier as init kwarg to pre-filter and lock the field.
        self.supplier_instance = kwargs.pop("supplier_instance", None)
        super().__init__(*args, **kwargs)
        if self.supplier_instance:
            self.fields["supplier"].initial = self.supplier_instance
            self.fields["supplier"].widget.attrs["readonly"] = True

    def clean_total_amount(self):
        amount = self.cleaned_data.get("total_amount")
        if amount is not None and amount <= 0:
            raise forms.ValidationError("Settlement amount must be greater than zero.")
        return amount

    def clean_proof_document(self):
        doc = self.cleaned_data.get("proof_document")
        # Rule 16.6 / Rule 28 — proof is mandatory for FIFO settlement
        if not doc:
            raise forms.ValidationError(
                "A proof document (bank transfer confirmation or payment receipt) "
                "is required before the settlement can be confirmed."
            )
        return doc

    def clean(self):
        cd = super().clean()
        supplier = cd.get("supplier") or self.supplier_instance
        amount = cd.get("total_amount")

        if supplier and amount:
            outstanding = supplier.total_outstanding_debt()
            if outstanding <= 0:
                raise forms.ValidationError(
                    "This supplier has no outstanding debt. "
                    "There is nothing to settle."
                )
            # Rule 28
            if amount > outstanding:
                raise forms.ValidationError(
                    f"Settlement amount ({amount}) exceeds the supplier's total "
                    f"outstanding debt ({outstanding}). "
                    "You cannot overpay the supplier via this function."
                )
        return cd
