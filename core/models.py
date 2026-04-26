"""
Core models: CompanyInformation, Settings, User Profile, DocumentAttachment.
"""

from django.db import models
from django.contrib.auth.models import User
from django.core.validators import MinValueValidator

# FIX: imports for GenericForeignKey must be at module level, not inside the class body
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType


class CompanyInformation(models.Model):
    """Singleton model holding factory identity details."""

    company_name = models.CharField(max_length=255)
    address = models.TextField(blank=True)
    tax_registration_number = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=50, blank=True)
    email = models.EmailField(blank=True)
    bank_account_details = models.TextField(
        blank=True, help_text="Bank details printed on invoices/receipts"
    )
    logo = models.ImageField(upload_to="company/", blank=True, null=True)

    class Meta:
        verbose_name = "Company Information"
        verbose_name_plural = "Company Information"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        pass

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self):
        return self.company_name


class Settings(models.Model):
    """Singleton model for system-wide thresholds and defaults."""

    operating_currency = models.CharField(max_length=3, default="DZD")
    default_tax_rate = models.DecimalField(
        max_digits=5, decimal_places=2, default=19.00, validators=[MinValueValidator(0)]
    )
    expense_approval_threshold = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=500.00,
        validators=[MinValueValidator(0)],
    )
    stock_adjustment_threshold = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=1000.00,
        validators=[MinValueValidator(0)],
    )
    high_value_delivery_threshold = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=5000.00,
        validators=[MinValueValidator(0)],
    )
    production_overconsumption_tolerance_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=10.00, validators=[MinValueValidator(0)]
    )
    production_underyield_tolerance_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=10.00, validators=[MinValueValidator(0)]
    )
    production_reject_tolerance_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=5.00, validators=[MinValueValidator(0)]
    )
    default_payment_terms_days = models.PositiveIntegerField(default=30)
    low_stock_alert_enabled = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Settings"
        verbose_name_plural = "Settings"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        pass

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self):
        return "System Settings"


class Profile(models.Model):
    ROLE_CHOICES = [
        ("administrator", "Administrator"),
        ("storekeeper", "Storekeeper"),
        ("production_manager", "Production Manager"),
        ("sales_staff", "Sales Staff"),
        ("accountant", "Accountant"),
        ("manager", "Manager / Business Owner"),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    role = models.CharField(max_length=30, choices=ROLE_CHOICES, default="sales_staff")
    phone = models.CharField(max_length=50, blank=True)
    department = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "User Profile"
        verbose_name_plural = "User Profiles"

    def __str__(self):
        return f"{self.user.get_full_name() or self.user.username} ({self.get_role_display()})"

    def is_administrator(self):
        return self.role == "administrator"

    def is_storekeeper(self):
        return self.role == "storekeeper"

    def is_production_manager(self):
        return self.role == "production_manager"

    def is_sales_staff(self):
        return self.role == "sales_staff"

    def is_accountant(self):
        return self.role == "accountant"

    def is_manager(self):
        return self.role == "manager"


class DocumentAttachment(models.Model):
    """
    Generic proof document attachment linked to any record via contenttypes.
    Used by: SupplierDeliveryNote, StockAdjustment, ProductionOrder, Expense, etc.
    """

    # FIX: these imports were incorrectly placed inside the class body in the original;
    # they are now at module level above.
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveIntegerField()
    content_object = GenericForeignKey("content_type", "object_id")

    file = models.FileField(upload_to="attachments/%Y/%m/")
    filename = models.CharField(max_length=255, blank=True)
    uploaded_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)
    description = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-uploaded_at"]
        verbose_name = "Document Attachment"
        verbose_name_plural = "Document Attachments"

    def __str__(self):
        return f"{self.filename or self.file.name} on {self.content_object}"
