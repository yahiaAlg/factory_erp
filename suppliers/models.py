"""
Suppliers models: Supplier, Delivery Notes, Invoices, Payments, FIFO Settlement, Receipts.
"""

from django.db import models
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.contrib.auth.models import User
from django.db.models import Sum


class Supplier(models.Model):
    STATUS_CHOICES = [("active", "Active"), ("inactive", "Inactive")]

    name = models.CharField(max_length=255)
    code = models.CharField(max_length=50, unique=True)
    contact_person = models.CharField(max_length=255, blank=True)
    phone = models.CharField(max_length=50, blank=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    tax_registration_number = models.CharField(max_length=100, blank=True)
    payment_terms_days = models.PositiveIntegerField(default=30)
    currency = models.CharField(max_length=3, default="DZD")
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="active")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Supplier"
        verbose_name_plural = "Suppliers"

    def __str__(self):
        return f"{self.code} — {self.name}"

    def total_outstanding_debt(self):
        total = SupplierInvoice.objects.filter(
            supplier=self, status__in=["issued", "partially_paid"]
        ).aggregate(total=Sum("balance_due"))["total"]
        return total or 0


class SupplierDeliveryNote(models.Model):
    STATUS_CHOICES = [
        ("draft", "Draft"),
        ("validated", "Validated"),
        ("cancelled", "Cancelled"),
    ]

    note_number = models.CharField(max_length=50, unique=True)
    supplier = models.ForeignKey(
        Supplier, on_delete=models.PROTECT, related_name="delivery_notes"
    )
    delivery_date = models.DateField()
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default="draft")
    total_value = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    notes = models.TextField(blank=True)
    # FIX: spec §14.6 Rule 22 — every document must be attributed to a creating user
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_supplier_notes",
    )
    validated_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="validated_supplier_notes",
    )
    validated_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cancelled_supplier_notes",
    )
    cancelled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-delivery_date"]
        verbose_name = "Supplier Delivery Note"
        verbose_name_plural = "Supplier Delivery Notes"

    def __str__(self):
        return f"{self.note_number} — {self.supplier.name}"

    def recalculate_total(self):
        total = self.lines.aggregate(total=Sum("total_line_value"))["total"] or 0
        self.total_value = total
        self.save(update_fields=["total_value"])


class SupplierDeliveryNoteLine(models.Model):
    delivery_note = models.ForeignKey(
        SupplierDeliveryNote, on_delete=models.CASCADE, related_name="lines"
    )
    raw_material = models.ForeignKey(
        "inventory.RawMaterial",
        on_delete=models.PROTECT,
        related_name="supplier_delivery_lines",
    )
    description = models.CharField(max_length=255, blank=True)
    quantity_received = models.DecimalField(
        max_digits=15, decimal_places=3, validators=[MinValueValidator(0)]
    )
    unit_of_measure = models.CharField(max_length=50)
    unit_price = models.DecimalField(
        max_digits=15, decimal_places=2, validators=[MinValueValidator(0)]
    )
    total_line_value = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    batch_number = models.CharField(max_length=100, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    damaged_flag = models.BooleanField(default=False)

    class Meta:
        verbose_name = "Delivery Note Line"
        verbose_name_plural = "Delivery Note Lines"

    def save(self, *args, **kwargs):
        self.total_line_value = (self.quantity_received or 0) * (self.unit_price or 0)
        super().save(*args, **kwargs)


class SupplierInvoice(models.Model):
    STATUS_CHOICES = [
        ("draft", "Draft"),
        ("issued", "Issued"),
        ("partially_paid", "Partially Paid"),
        ("paid", "Paid"),
        ("cancelled", "Cancelled"),
    ]

    invoice_number = models.CharField(max_length=50, unique=True)
    supplier = models.ForeignKey(
        Supplier, on_delete=models.PROTECT, related_name="invoices"
    )
    invoice_date = models.DateField()
    due_date = models.DateField()
    delivery_notes = models.ManyToManyField(
        SupplierDeliveryNote, related_name="invoices", blank=True
    )
    subtotal = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    balance_due = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default="draft")
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_supplier_invoices",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-invoice_date"]
        verbose_name = "Supplier Invoice"
        verbose_name_plural = "Supplier Invoices"

    def __str__(self):
        return f"{self.invoice_number} — {self.supplier.name}"

    def recalculate_balance(self):
        # FIX: original only summed SupplierPayment (Mode 1). Mode 2 FIFO allocations
        # are stored in SupplierAccountPaymentAllocation and must also be included,
        # otherwise FIFO settlements never reduce balance_due.
        direct_paid = (
            self.payments.filter(status="applied").aggregate(total=Sum("amount_paid"))[
                "total"
            ]
            or 0
        )
        fifo_paid = (
            self.fifo_allocations.filter(account_payment__status="applied").aggregate(
                total=Sum("amount_applied")
            )["total"]
            or 0
        )
        total_paid = direct_paid + fifo_paid
        self.balance_due = self.total_amount - total_paid
        if self.balance_due <= 0:
            self.status = "paid"
        elif total_paid > 0:
            self.status = "partially_paid"
        else:
            self.status = "issued" if self.status != "draft" else "draft"
        self.save(update_fields=["balance_due", "status"])


class SupplierPayment(models.Model):
    """Mode 1: Per-invoice direct payment."""

    STATUS_CHOICES = [
        ("draft", "Draft"),
        ("applied", "Applied"),
        ("cancelled", "Cancelled"),
    ]

    invoice = models.ForeignKey(
        SupplierInvoice, on_delete=models.PROTECT, related_name="payments"
    )
    payment_date = models.DateField()
    amount_paid = models.DecimalField(
        max_digits=15, decimal_places=2, validators=[MinValueValidator(0)]
    )
    payment_method = models.CharField(
        max_length=50,
        choices=[
            ("bank_transfer", "Bank Transfer"),
            ("cheque", "Cheque"),
            ("cash", "Cash"),
            ("other", "Other"),
        ],
    )
    reference = models.CharField(max_length=255, blank=True)
    notes = models.TextField(blank=True)
    proof_document = models.FileField(
        upload_to="payments/supplier/", blank=True, null=True
    )
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default="draft")
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="supplier_payments",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Supplier Payment"
        verbose_name_plural = "Supplier Payments"

    def __str__(self):
        return f"Payment {self.id} — {self.invoice.invoice_number}"


class SupplierAccountPayment(models.Model):
    """Mode 2: FIFO lump-sum settlement header."""

    STATUS_CHOICES = [
        ("draft", "Draft"),
        ("applied", "Applied"),
        ("cancelled", "Cancelled"),
    ]

    supplier = models.ForeignKey(
        Supplier, on_delete=models.PROTECT, related_name="account_payments"
    )
    payment_number = models.CharField(max_length=50, unique=True)
    payment_date = models.DateField()
    total_amount = models.DecimalField(
        max_digits=15, decimal_places=2, validators=[MinValueValidator(0)]
    )
    payment_method = models.CharField(
        max_length=50,
        choices=[
            ("bank_transfer", "Bank Transfer"),
            ("cheque", "Cheque"),
            ("cash", "Cash"),
            ("other", "Other"),
        ],
    )
    bank_reference = models.CharField(max_length=255, blank=True)
    notes = models.TextField(blank=True)
    proof_document = models.FileField(
        upload_to="payments/supplier_settlement/", blank=True, null=True
    )
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default="draft")
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="supplier_account_payments",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    applied_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-payment_date"]
        verbose_name = "Supplier Account Payment"
        verbose_name_plural = "Supplier Account Payments"

    def __str__(self):
        return f"{self.payment_number} — {self.supplier.name}"


class SupplierAccountPaymentAllocation(models.Model):
    """Individual allocation of a FIFO settlement to a specific invoice."""

    account_payment = models.ForeignKey(
        SupplierAccountPayment, on_delete=models.CASCADE, related_name="allocations"
    )
    invoice = models.ForeignKey(
        SupplierInvoice, on_delete=models.PROTECT, related_name="fifo_allocations"
    )
    amount_applied = models.DecimalField(
        max_digits=15, decimal_places=2, validators=[MinValueValidator(0)]
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "FIFO Allocation"
        verbose_name_plural = "FIFO Allocations"

    def __str__(self):
        return f"{self.account_payment.payment_number} → {self.invoice.invoice_number}: {self.amount_applied}"


class PurchaseReceipt(models.Model):
    STATUS_CHOICES = [
        ("issued", "Issued"),
        ("voided", "Voided"),
    ]

    receipt_number = models.CharField(max_length=50, unique=True)
    receipt_date = models.DateField()
    supplier = models.ForeignKey(
        Supplier, on_delete=models.PROTECT, related_name="purchase_receipts"
    )
    # Exactly one of the two FK fields below must be non-null (enforced in clean()).
    supplier_payment = models.ForeignKey(
        SupplierPayment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="purchase_receipt",
    )
    account_payment = models.ForeignKey(
        SupplierAccountPayment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="purchase_receipt",
    )
    total_amount_paid = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    payment_method = models.CharField(max_length=50, blank=True)
    bank_reference = models.CharField(max_length=255, blank=True)
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="issued")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-receipt_date"]
        verbose_name = "Purchase Receipt"
        verbose_name_plural = "Purchase Receipts"

    def __str__(self):
        return self.receipt_number

    def clean(self):
        # FIX: spec §19.3.1 — a receipt is generated from exactly one payment source
        has_direct = self.supplier_payment_id is not None
        has_fifo = self.account_payment_id is not None
        if has_direct == has_fifo:  # both set or neither set
            raise ValidationError(
                "A PurchaseReceipt must be linked to exactly one payment source: "
                "either supplier_payment (Mode 1) or account_payment (Mode 2 FIFO), not both or neither."
            )
