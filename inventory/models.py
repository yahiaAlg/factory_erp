"""
Inventory models: RawMaterial, FinishedProduct, StockAdjustment, StockMovement.
"""

from django.db import models
from django.core.validators import MinValueValidator
from django.contrib.auth.models import User


class RawMaterial(models.Model):
    STATUS_CHOICES = [("active", "Active"), ("inactive", "Inactive")]

    name = models.CharField(max_length=255)
    code = models.CharField(max_length=50, unique=True)
    category = models.CharField(max_length=100, blank=True)
    unit_of_measure = models.CharField(max_length=50)
    minimum_stock_level = models.DecimalField(
        max_digits=15, decimal_places=3, default=0
    )
    current_stock = models.DecimalField(max_digits=15, decimal_places=3, default=0)
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="active")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Raw Material"
        verbose_name_plural = "Raw Materials"

    def __str__(self):
        return f"{self.code} — {self.name}"


class FinishedProduct(models.Model):
    STATUS_CHOICES = [("active", "Active"), ("discontinued", "Discontinued")]

    name = models.CharField(max_length=255)
    code = models.CharField(max_length=50, unique=True)
    category = models.CharField(max_length=100, blank=True)
    unit_of_measure = models.CharField(max_length=50)
    sales_price = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    minimum_stock_level = models.DecimalField(
        max_digits=15, decimal_places=3, default=0
    )
    current_stock = models.DecimalField(max_digits=15, decimal_places=3, default=0)
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default="active")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Finished Product"
        verbose_name_plural = "Finished Products"

    def __str__(self):
        return f"{self.code} — {self.name}"


class StockAdjustment(models.Model):
    STATUS_CHOICES = [
        ("draft", "Draft"),
        ("approved", "Approved"),
        ("rejected", "Rejected"),
        ("auto_validated", "Auto-Validated"),
    ]
    ADJUSTMENT_TYPE_CHOICES = [("increase", "Increase"), ("decrease", "Decrease")]
    TARGET_TYPE_CHOICES = [
        ("raw_material", "Raw Material"),
        ("finished_product", "Finished Product"),
    ]

    raw_material = models.ForeignKey(
        RawMaterial,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="stock_adjustments",
    )
    finished_product = models.ForeignKey(
        FinishedProduct,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="stock_adjustments",
    )
    target_type = models.CharField(max_length=20, choices=TARGET_TYPE_CHOICES)
    adjustment_type = models.CharField(max_length=10, choices=ADJUSTMENT_TYPE_CHOICES)
    quantity = models.DecimalField(
        max_digits=15, decimal_places=3, validators=[MinValueValidator(0)]
    )
    reason = (
        models.TextField()
    )  # blank=False by default — spec Rule 3: reason is mandatory
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default="draft")
    # NOTE: proof_document is intentionally kept here as a direct upload for convenience,
    # but the primary proof attachment mechanism is DocumentAttachment (generic FK).
    # Rule 24 enforcement (block submission without document) must be done in the view/form.
    proof_document = models.FileField(upload_to="adjustments/", blank=True, null=True)
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_adjustments",
    )
    approved_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_adjustments",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    # FIX: add rejection_reason so approvers can explain a reject (mirrors Expense pattern)
    rejection_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Stock Adjustment"
        verbose_name_plural = "Stock Adjustments"

    def __str__(self):
        target = self.raw_material or self.finished_product
        return (
            f"Adjustment {self.id} — {target} ({self.adjustment_type} {self.quantity})"
        )


class StockMovement(models.Model):
    MOVEMENT_TYPE_CHOICES = [
        ("delivery_receipt", "Delivery Receipt"),
        ("production_consumption", "Production Consumption"),
        ("production_output", "Production Output"),
        ("delivery_dispatch", "Delivery Dispatch"),
        ("adjustment", "Adjustment"),
        ("return", "Return"),
    ]

    raw_material = models.ForeignKey(
        RawMaterial,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="movements",
    )
    finished_product = models.ForeignKey(
        FinishedProduct,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="movements",
    )
    movement_type = models.CharField(max_length=25, choices=MOVEMENT_TYPE_CHOICES)
    quantity = models.DecimalField(max_digits=15, decimal_places=3)
    reference_document = models.CharField(max_length=100, blank=True)
    balance_after = models.DecimalField(max_digits=15, decimal_places=3, default=0)
    notes = models.TextField(blank=True)
    # FIX: spec §14.6 Rule 22 — every action must be attributed to a user
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stock_movements",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Stock Movement"
        verbose_name_plural = "Stock Movements"

    def __str__(self):
        target = self.raw_material or self.finished_product
        return f"{self.movement_type} — {target} ({self.quantity})"
