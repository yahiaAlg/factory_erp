"""
Production forms.

Rule 2  — Production order cannot be confirmed if any raw material is insufficient.
           Checked in ProductionOrderConfirmForm.clean().
Rule 15 — Formula must be active.
Rule 17 — Actual consumption must be recorded before completion.
Rule 25 — Deviations above tolerance require an incident report attachment.
"""

from decimal import Decimal

from django import forms
from django.forms import inlineformset_factory

from core.models import Settings
from inventory.models import RawMaterial
from .models import (
    Formula,
    FormulaIngredient,
    ProductionOrder,
    ProductionOrderIngredient,
    ProductionCompletionEntry,
)


# ── Formula ───────────────────────────────────────────────────────────────────


class FormulaForm(forms.ModelForm):
    class Meta:
        model = Formula
        fields = [
            "name",
            "code",
            "finished_product",
            "output_quantity",
            "output_unit",
            "status",
            "notes",
        ]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}

    def clean_output_quantity(self):
        qty = self.cleaned_data.get("output_quantity")
        if qty is not None and qty <= 0:
            raise forms.ValidationError("Output quantity must be greater than zero.")
        return qty


class FormulaIngredientForm(forms.ModelForm):
    class Meta:
        model = FormulaIngredient
        fields = ["raw_material", "quantity_required", "unit_of_measure", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 2})}

    def clean_quantity_required(self):
        qty = self.cleaned_data.get("quantity_required")
        if qty is not None and qty <= 0:
            raise forms.ValidationError("Quantity required must be greater than zero.")
        return qty


FormulaIngredientFormSet = inlineformset_factory(
    Formula,
    FormulaIngredient,
    form=FormulaIngredientForm,
    extra=1,
    min_num=1,
    validate_min=True,
    can_delete=True,
)


# ── Production Order — Create / Edit (Draft only) ─────────────────────────────


class ProductionOrderForm(forms.ModelForm):
    """
    Rule 15 — Only active formulas are selectable.
    Editing is only allowed while the order is in Draft status; the view must
    enforce lock-down for In Progress / Completed orders.
    """

    class Meta:
        model = ProductionOrder
        fields = [
            "order_number",
            "product",
            "formula",
            "planned_quantity",
            "planned_start_date",
            "planned_end_date",
            "priority",
            "notes",
        ]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Rule 15 — only active formulas
        self.fields["formula"].queryset = Formula.objects.filter(status="active")

    def clean_planned_quantity(self):
        qty = self.cleaned_data.get("planned_quantity")
        if qty is not None and qty <= 0:
            raise forms.ValidationError("Planned quantity must be greater than zero.")
        return qty

    def clean(self):
        cd = super().clean()
        start = cd.get("planned_start_date")
        end = cd.get("planned_end_date")
        if start and end and end < start:
            raise forms.ValidationError(
                "Planned end date cannot be earlier than the planned start date."
            )
        formula = cd.get("formula")
        product = cd.get("product")
        if formula and product and formula.finished_product_id != product.pk:
            raise forms.ValidationError(
                "The selected formula does not produce this finished product. "
                "Please select a formula that matches the chosen product."
            )
        return cd


# ── Production Order — Confirm (material check) ───────────────────────────────


class ProductionOrderConfirmForm(forms.Form):
    """
    Rule 2 — All required materials must have sufficient stock before
              the order can move from Draft → Confirmed.
    This form is shown to the Production Manager as a confirmation step.
    It performs the availability check and surfaces shortfalls as errors.
    """

    confirm = forms.BooleanField(
        label="I confirm all materials are available and the order is ready to execute.",
        required=True,
    )

    def __init__(self, *args, production_order=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.production_order = production_order
        self._shortfalls = []

    def clean(self):
        cd = super().clean()
        order = self.production_order
        if not order:
            return cd

        formula = order.formula
        planned_qty = order.planned_quantity
        # Scale factor: how many formula-batches does this order represent?
        if not formula.output_quantity or formula.output_quantity == 0:
            raise forms.ValidationError(
                "Formula output quantity is zero — cannot scale."
            )
        scale = planned_qty / formula.output_quantity

        shortfalls = []
        for ingredient in formula.ingredients.select_related("raw_material"):
            required = ingredient.quantity_required * scale
            available = ingredient.raw_material.current_stock
            if available < required:
                shortfalls.append(
                    f"{ingredient.raw_material.name}: "
                    f"required {required:.3f}, available {available:.3f} "
                    f"(short by {required - available:.3f} {ingredient.unit_of_measure})"
                )
        if shortfalls:
            self._shortfalls = shortfalls
            raise forms.ValidationError(
                "Cannot confirm — insufficient raw material stock:\n"
                + "\n".join(shortfalls)
            )
        return cd


# ── Production Order Ingredient (actual consumption) ─────────────────────────


class ProductionOrderIngredientForm(forms.ModelForm):
    class Meta:
        model = ProductionOrderIngredient
        fields = ["raw_material", "planned_quantity", "actual_quantity", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 2})}

    def clean_actual_quantity(self):
        qty = self.cleaned_data.get("actual_quantity")
        if qty is not None and qty < 0:
            raise forms.ValidationError("Actual quantity cannot be negative.")
        return qty


ProductionOrderIngredientFormSet = inlineformset_factory(
    ProductionOrder,
    ProductionOrderIngredient,
    form=ProductionOrderIngredientForm,
    extra=0,
    min_num=1,
    validate_min=True,
    can_delete=False,  # ingredients are locked once set; corrections via admin
)


# ── Production Order Completion ────────────────────────────────────────────────


class ProductionOrderCompletionForm(forms.ModelForm):
    """
    Rule 17 — actual consumption must be filled on all ingredients before
               completion (checked via formset in the view).
    Rule 25 — deviations above tolerance require an incident report.
               Checked here against Settings thresholds.

    The proof_document field is a virtual FileField; the actual attachment is
    stored via DocumentAttachment (GenericFK). The view is responsible for
    creating the DocumentAttachment record; this form just validates presence.
    """

    incident_report = forms.FileField(
        required=False,
        label="Incident / Quality Report (PDF / JPEG / PNG)",
        help_text=(
            "Required when over-consumption, under-yield, or reject rate "
            "exceeds configured tolerance thresholds."
        ),
    )

    class Meta:
        model = ProductionOrder
        fields = [
            "actual_quantity_produced",
            "rejected_quantity",
            "completion_date",
            "completion_notes",
        ]
        widgets = {"completion_notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        # Pass actual_ingredients queryset result so we can compute deviations.
        self.actual_ingredients = kwargs.pop("actual_ingredients", [])
        super().__init__(*args, **kwargs)

    def clean_actual_quantity_produced(self):
        qty = self.cleaned_data.get("actual_quantity_produced")
        if qty is not None and qty < 0:
            raise forms.ValidationError("Actual quantity produced cannot be negative.")
        return qty

    def clean_rejected_quantity(self):
        qty = self.cleaned_data.get("rejected_quantity")
        if qty is not None and qty < 0:
            raise forms.ValidationError("Rejected quantity cannot be negative.")
        return qty

    def clean(self):
        cd = super().clean()
        order = self.instance
        settings = Settings.load()

        actual_good = cd.get("actual_quantity_produced", Decimal("0"))
        rejected = cd.get("rejected_quantity", Decimal("0"))
        planned = order.planned_quantity or Decimal("1")

        deviations = []

        # Rule 25a — over-consumption
        overconsumption_tol = (
            settings.production_overconsumption_tolerance_percent / 100
        )
        for ingredient in self.actual_ingredients:
            if not ingredient.planned_quantity or ingredient.planned_quantity == 0:
                continue
            over_ratio = (
                ingredient.actual_quantity - ingredient.planned_quantity
            ) / ingredient.planned_quantity
            if over_ratio > overconsumption_tol:
                deviations.append(
                    f"Over-consumption of {ingredient.raw_material.name}: "
                    f"{over_ratio * 100:.1f}% above plan "
                    f"(tolerance {settings.production_overconsumption_tolerance_percent}%)."
                )

        # Rule 25b — under-yield
        underyield_tol = settings.production_underyield_tolerance_percent / 100
        if planned > 0 and actual_good is not None:
            yield_ratio = (planned - actual_good) / planned
            if yield_ratio > underyield_tol:
                deviations.append(
                    f"Under-yield: produced {actual_good} vs planned {planned} "
                    f"({yield_ratio * 100:.1f}% below plan, "
                    f"tolerance {settings.production_underyield_tolerance_percent}%)."
                )

        # Rule 25c — reject rate
        reject_tol = settings.production_reject_tolerance_percent / 100
        if planned > 0 and rejected is not None:
            reject_ratio = rejected / planned
            if reject_ratio > reject_tol:
                deviations.append(
                    f"Reject rate {reject_ratio * 100:.1f}% exceeds tolerance "
                    f"({settings.production_reject_tolerance_percent}%): "
                    f"{rejected} rejected out of {planned} planned."
                )

        if deviations:
            doc = cd.get("incident_report")
            if not doc:
                raise forms.ValidationError(
                    "Production deviations detected — an incident or quality report "
                    "must be attached before this order can be closed:\n"
                    + "\n".join(deviations)
                )
        return cd


# ── Partial Completion Entry (§6.3.7) ─────────────────────────────────────────


class ProductionCompletionEntryForm(forms.ModelForm):
    class Meta:
        model = ProductionCompletionEntry
        fields = ["quantity_produced", "rejected_quantity", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 2})}

    def clean_quantity_produced(self):
        qty = self.cleaned_data.get("quantity_produced")
        if qty is not None and qty <= 0:
            raise forms.ValidationError(
                "Quantity produced in this partial entry must be greater than zero."
            )
        return qty

    def clean_rejected_quantity(self):
        qty = self.cleaned_data.get("rejected_quantity")
        if qty is not None and qty < 0:
            raise forms.ValidationError("Rejected quantity cannot be negative.")
        return qty

    def clean(self):
        cd = super().clean()
        produced = cd.get("quantity_produced", Decimal("0"))
        rejected = cd.get("rejected_quantity", Decimal("0"))
        if rejected and produced and rejected >= produced:
            raise forms.ValidationError(
                "Rejected quantity cannot be equal to or greater than quantity produced. "
                "At least some good units must be recorded in each partial entry."
            )
        return cd
