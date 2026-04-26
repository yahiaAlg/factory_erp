"""
Production models: Formula, FormulaIngredient, ProductionOrder, ProductionOrderIngredient, ProductionCompletion.
"""

from django.db import models
from django.core.validators import MinValueValidator
from django.contrib.auth.models import User


class Formula(models.Model):
    STATUS_CHOICES = [("active", "Active"), ("archived", "Archived")]

    name = models.CharField(max_length=255)
    code = models.CharField(max_length=50, unique=True)
    finished_product = models.ForeignKey(
        "inventory.FinishedProduct", on_delete=models.PROTECT, related_name="formulas"
    )
    output_quantity = models.DecimalField(
        max_digits=15, decimal_places=3, validators=[MinValueValidator(0)]
    )
    output_unit = models.CharField(max_length=50)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="active")
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Formula"
        verbose_name_plural = "Formulas"

    def __str__(self):
        return f"{self.code} — {self.name}"


class FormulaIngredient(models.Model):
    formula = models.ForeignKey(
        Formula, on_delete=models.CASCADE, related_name="ingredients"
    )
    raw_material = models.ForeignKey(
        "inventory.RawMaterial",
        on_delete=models.PROTECT,
        related_name="formula_ingredients",
    )
    quantity_required = models.DecimalField(
        max_digits=15, decimal_places=3, validators=[MinValueValidator(0)]
    )
    unit_of_measure = models.CharField(max_length=50)
    notes = models.TextField(blank=True)

    class Meta:
        verbose_name = "Formula Ingredient"
        verbose_name_plural = "Formula Ingredients"

    def __str__(self):
        return (
            f"{self.formula.code} — {self.raw_material.name} ({self.quantity_required})"
        )


class ProductionOrder(models.Model):
    STATUS_CHOICES = [
        ("draft", "Draft"),
        ("confirmed", "Confirmed"),
        ("in_progress", "In Progress"),
        ("completed", "Completed"),
        ("cancelled", "Cancelled"),
    ]
    PRIORITY_CHOICES = [("low", "Low"), ("normal", "Normal"), ("high", "High")]

    order_number = models.CharField(max_length=50, unique=True)
    product = models.ForeignKey(
        "inventory.FinishedProduct",
        on_delete=models.PROTECT,
        related_name="production_orders",
    )
    formula = models.ForeignKey(
        Formula, on_delete=models.PROTECT, related_name="production_orders"
    )
    planned_quantity = models.DecimalField(
        max_digits=15, decimal_places=3, validators=[MinValueValidator(0)]
    )
    planned_start_date = models.DateField()
    planned_end_date = models.DateField(null=True, blank=True)
    priority = models.CharField(
        max_length=10, choices=PRIORITY_CHOICES, default="normal"
    )
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default="draft")

    # Completion fields
    actual_quantity_produced = models.DecimalField(
        max_digits=15, decimal_places=3, default=0, validators=[MinValueValidator(0)]
    )
    rejected_quantity = models.DecimalField(
        max_digits=15, decimal_places=3, default=0, validators=[MinValueValidator(0)]
    )
    completion_date = models.DateField(null=True, blank=True)
    completion_notes = models.TextField(blank=True)
    completed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="completed_orders",
    )

    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_orders",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # NOTE: Proof documents for production deviations (spec §6.3.6 / Rule 25) are handled
    # via DocumentAttachment (generic FK on core). Enforcement — blocking completion without
    # an attached incident report when tolerances are exceeded — must be implemented in the
    # view/form layer. No direct FileField here to avoid duplicating the attachment mechanism.

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Production Order"
        verbose_name_plural = "Production Orders"

    def __str__(self):
        return f"{self.order_number} — {self.product.name} ({self.status})"


class ProductionOrderIngredient(models.Model):
    """Actual raw material consumption recorded for a production order."""

    production_order = models.ForeignKey(
        ProductionOrder, on_delete=models.CASCADE, related_name="actual_ingredients"
    )
    raw_material = models.ForeignKey(
        "inventory.RawMaterial",
        on_delete=models.PROTECT,
        related_name="production_consumptions",
    )
    planned_quantity = models.DecimalField(
        max_digits=15, decimal_places=3, validators=[MinValueValidator(0)]
    )
    actual_quantity = models.DecimalField(
        max_digits=15, decimal_places=3, default=0, validators=[MinValueValidator(0)]
    )
    notes = models.TextField(blank=True)

    class Meta:
        verbose_name = "Production Order Ingredient"
        verbose_name_plural = "Production Order Ingredients"

    def __str__(self):
        return f"{self.production_order.order_number} — {self.raw_material.name}"


class ProductionCompletionEntry(models.Model):
    """Partial completion records without closing the order (spec §6.3.7)."""

    production_order = models.ForeignKey(
        ProductionOrder, on_delete=models.CASCADE, related_name="completion_entries"
    )
    quantity_produced = models.DecimalField(
        max_digits=15, decimal_places=3, validators=[MinValueValidator(0)]
    )
    rejected_quantity = models.DecimalField(max_digits=15, decimal_places=3, default=0)
    # FIX: spec §14.6 Rule 22 — all actions attributed; also needed for audit log event
    # 'partial_completion' to record who submitted the partial entry.
    recorded_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="production_completion_entries",
    )
    recorded_at = models.DateTimeField(auto_now_add=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-recorded_at"]
        verbose_name = "Production Completion Entry"
        verbose_name_plural = "Production Completion Entries"

    def __str__(self):
        return f"Entry {self.id} for {self.production_order.order_number}"
