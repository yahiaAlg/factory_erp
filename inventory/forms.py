"""
Inventory forms.

Rule 3  — Stock adjustments require a mandatory reason.
Rule 4  — Adjustments above the threshold need Administrator approval
           (auto_validated vs draft status is decided here).
Rule 24 — All stock adjustments require an attached proof document before
           submission. System blocks submission if no document is attached.
"""

from django import forms
from core.models import Settings
from .models import RawMaterial, FinishedProduct, StockAdjustment


class RawMaterialForm(forms.ModelForm):
    class Meta:
        model = RawMaterial
        fields = [
            "name",
            "code",
            "category",
            "unit_of_measure",
            "minimum_stock_level",
            "notes",
            "status",
        ]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}

    def clean_minimum_stock_level(self):
        v = self.cleaned_data.get("minimum_stock_level")
        if v is not None and v < 0:
            raise forms.ValidationError("Minimum stock level cannot be negative.")
        return v


class FinishedProductForm(forms.ModelForm):
    class Meta:
        model = FinishedProduct
        fields = [
            "name",
            "code",
            "category",
            "unit_of_measure",
            "sales_price",
            "minimum_stock_level",
            "notes",
            "status",
        ]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}

    def clean_sales_price(self):
        v = self.cleaned_data.get("sales_price")
        if v is not None and v < 0:
            raise forms.ValidationError("Sales price cannot be negative.")
        return v

    def clean_minimum_stock_level(self):
        v = self.cleaned_data.get("minimum_stock_level")
        if v is not None and v < 0:
            raise forms.ValidationError("Minimum stock level cannot be negative.")
        return v


class StockAdjustmentForm(forms.ModelForm):
    """
    Rule 3  — reason is non-blank (model blank=False covers DB; we add a
               friendlier message here).
    Rule 4  — above-threshold adjustments stay in 'draft' for Admin approval;
               below-threshold are auto-validated. This decision is surfaced
               via the `requires_approval` property so views can act on it.
    Rule 24 — proof_document is mandatory; clean() blocks submission if absent.
    """

    class Meta:
        model = StockAdjustment
        fields = [
            "target_type",
            "raw_material",
            "finished_product",
            "adjustment_type",
            "quantity",
            "reason",
            "proof_document",
        ]
        widgets = {"reason": forms.Textarea(attrs={"rows": 3})}

    def clean_reason(self):
        # Rule 3
        reason = self.cleaned_data.get("reason", "").strip()
        if not reason:
            raise forms.ValidationError(
                "A written reason is mandatory for every stock adjustment."
            )
        return reason

    def clean_quantity(self):
        qty = self.cleaned_data.get("quantity")
        if qty is not None and qty <= 0:
            raise forms.ValidationError(
                "Adjustment quantity must be greater than zero."
            )
        return qty

    def clean_proof_document(self):
        # Rule 24 — block submission without a proof document
        doc = self.cleaned_data.get("proof_document")
        if not doc:
            raise forms.ValidationError(
                "A supporting proof document is required for all stock adjustments. "
                "Please attach a physical count sheet, waste disposal record, or "
                "equivalent document before submitting."
            )
        return doc

    def clean(self):
        cd = super().clean()
        target_type = cd.get("target_type")
        raw_material = cd.get("raw_material")
        finished_product = cd.get("finished_product")

        if target_type == "raw_material" and not raw_material:
            raise forms.ValidationError("Please select the raw material to adjust.")
        if target_type == "finished_product" and not finished_product:
            raise forms.ValidationError("Please select the finished product to adjust.")
        # Prevent supplying both targets simultaneously
        if raw_material and finished_product:
            raise forms.ValidationError(
                "An adjustment can target either a raw material or a finished "
                "product — not both."
            )
        return cd

    @property
    def requires_approval(self):
        """
        Rule 4 — True when the adjustment quantity exceeds the configured
        threshold and therefore must wait for Administrator approval.
        Call this after is_valid() to decide the initial status to set.
        """
        qty = self.cleaned_data.get("quantity")
        if qty is None:
            return False
        threshold = Settings.load().stock_adjustment_threshold
        return qty > threshold
