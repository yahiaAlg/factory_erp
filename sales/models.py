"""
Sales models: Client Delivery Notes, Invoices, Payments, Sales Receipts.
"""

from django.db import models
from django.core.validators import MinValueValidator
from django.contrib.auth.models import User
from django.db.models import Sum


class ClientDeliveryNote(models.Model):
    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('confirmed', 'Confirmed'),
        ('dispatched', 'Dispatched'),
        ('delivered', 'Delivered'),
        ('invoiced', 'Invoiced'),
        ('cancelled', 'Cancelled'),
    ]

    note_number = models.CharField(max_length=50, unique=True)
    client = models.ForeignKey('clients.Client', on_delete=models.PROTECT, related_name='delivery_notes')
    delivery_date = models.DateField()
    client_purchase_order = models.CharField(max_length=100, blank=True)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default='draft')
    total_value = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    notes = models.TextField(blank=True)
    is_return = models.BooleanField(default=False, help_text="Return delivery note")
    dispatched_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='dispatched_notes')
    dispatched_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='created_delivery_notes')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-delivery_date']
        verbose_name = "Client Delivery Note"
        verbose_name_plural = "Client Delivery Notes"

    def __str__(self):
        return f"{self.note_number} — {self.client.name}"

    def recalculate_total(self):
        total = self.lines.aggregate(total=Sum('total_line_value'))['total'] or 0
        self.total_value = total
        self.save(update_fields=['total_value'])


class ClientDeliveryNoteLine(models.Model):
    delivery_note = models.ForeignKey(ClientDeliveryNote, on_delete=models.CASCADE, related_name='lines')
    product = models.ForeignKey('inventory.FinishedProduct', on_delete=models.PROTECT, related_name='delivery_lines')
    description = models.CharField(max_length=255, blank=True)
    quantity = models.DecimalField(max_digits=15, decimal_places=3, validators=[MinValueValidator(0)])
    unit_of_measure = models.CharField(max_length=50)
    unit_price = models.DecimalField(max_digits=15, decimal_places=2, validators=[MinValueValidator(0)])
    discount_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    total_line_value = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    batch_number = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)
    invoiced_quantity = models.DecimalField(max_digits=15, decimal_places=3, default=0)

    class Meta:
        verbose_name = "Client Delivery Note Line"
        verbose_name_plural = "Client Delivery Note Lines"

    def save(self, *args, **kwargs):
        qty = self.quantity or 0
        price = self.unit_price or 0
        disc = self.discount_amount or 0
        self.total_line_value = (qty * price) - disc
        super().save(*args, **kwargs)

    def remaining_to_invoice(self):
        return (self.quantity or 0) - (self.invoiced_quantity or 0)


class ClientInvoice(models.Model):
    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('issued', 'Issued'),
        ('partially_paid', 'Partially Paid'),
        ('paid', 'Paid'),
        ('cancelled', 'Cancelled'),
    ]

    invoice_number = models.CharField(max_length=50, unique=True)
    client = models.ForeignKey('clients.Client', on_delete=models.PROTECT, related_name='invoices')
    invoice_date = models.DateField()
    due_date = models.DateField()
    delivery_notes = models.ManyToManyField(ClientDeliveryNote, related_name='invoices', blank=True)
    subtotal = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    discount_total = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    total_amount_due = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    amount_paid = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    balance_due = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default='draft')
    payment_instructions = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='created_invoices')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-invoice_date']
        verbose_name = "Client Invoice"
        verbose_name_plural = "Client Invoices"

    def __str__(self):
        return f"{self.invoice_number} — {self.client.name}"

    def recalculate_balance(self):
        paid = self.payments.filter(status='applied').aggregate(total=Sum('amount_paid'))['total'] or 0
        self.amount_paid = paid
        self.balance_due = self.total_amount_due - paid
        if self.balance_due <= 0:
            self.status = 'paid'
        elif paid > 0:
            self.status = 'partially_paid'
        else:
            self.status = 'issued' if self.status != 'draft' else 'draft'
        self.save(update_fields=['amount_paid', 'balance_due', 'status'])


class ClientInvoiceLine(models.Model):
    invoice = models.ForeignKey(ClientInvoice, on_delete=models.CASCADE, related_name='lines')
    product = models.ForeignKey('inventory.FinishedProduct', on_delete=models.PROTECT, related_name='invoice_lines')
    description = models.CharField(max_length=255, blank=True)
    quantity = models.DecimalField(max_digits=15, decimal_places=3, validators=[MinValueValidator(0)])
    unit_of_measure = models.CharField(max_length=50)
    unit_price = models.DecimalField(max_digits=15, decimal_places=2, validators=[MinValueValidator(0)])
    discount_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    line_total = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    notes = models.TextField(blank=True)

    class Meta:
        verbose_name = "Client Invoice Line"
        verbose_name_plural = "Client Invoice Lines"

    def save(self, *args, **kwargs):
        self.line_total = (self.quantity or 0) * (self.unit_price or 0) - (self.discount_amount or 0)
        super().save(*args, **kwargs)


class ClientPayment(models.Model):
    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('applied', 'Applied'),
        ('cancelled', 'Cancelled'),
    ]

    invoice = models.ForeignKey(ClientInvoice, on_delete=models.PROTECT, related_name='payments')
    payment_date = models.DateField()
    amount_paid = models.DecimalField(max_digits=15, decimal_places=2, validators=[MinValueValidator(0)])
    payment_method = models.CharField(max_length=50, choices=[
        ('bank_transfer', 'Bank Transfer'),
        ('cheque', 'Cheque'),
        ('cash', 'Cash'),
        ('other', 'Other'),
    ])
    reference = models.CharField(max_length=255, blank=True)
    notes = models.TextField(blank=True)
    proof_document = models.FileField(upload_to='payments/client/', blank=True, null=True)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default='draft')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='client_payments')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Client Payment"
        verbose_name_plural = "Client Payments"

    def __str__(self):
        return f"Payment {self.id} — {self.invoice.invoice_number}"


class SalesReceipt(models.Model):
    STATUS_CHOICES = [
        ('issued', 'Issued'),
        ('voided', 'Voided'),
    ]

    receipt_number = models.CharField(max_length=50, unique=True)
    receipt_date = models.DateField()
    client = models.ForeignKey('clients.Client', on_delete=models.PROTECT, related_name='sales_receipts')
    client_payment = models.ForeignKey(ClientPayment, on_delete=models.SET_NULL, null=True, blank=True, related_name='sales_receipt')
    total_amount_received = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    payment_method = models.CharField(max_length=50, blank=True)
    payment_reference = models.CharField(max_length=255, blank=True)
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='issued')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-receipt_date']
        verbose_name = "Sales Receipt"
        verbose_name_plural = "Sales Receipts"

    def __str__(self):
        return self.receipt_number
