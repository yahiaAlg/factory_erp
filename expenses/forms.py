"""
Expenses forms.

Rule 19 — Expense must have a category and amount > 0.
Rule 20 — Expenses above the threshold stay in Draft; require Admin/Manager approval.
Rule 26 — Expenses above the threshold require a proof document; system blocks.
           Below threshold, absence is allowed but flagged (handled in view/signal).
"""

from django import forms
from core.models import Settings
from .models import ExpenseCategory, Expense


class ExpenseCategoryForm(forms.ModelForm):
    class Meta:
        model = ExpenseCategory
        fields = ["name", "description", "active"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}


class ExpenseForm(forms.ModelForm):
    """
    Rule 19 — category and amount are required (model-level + clean).
    Rule 26 — proof_document mandatory when amount > expense_approval_threshold.
    """

    class Meta:
        model = Expense
        fields = [
            "expense_date",
            "category",
            "description",
            "amount",
            "currency",
            "supplier_payee",
            "payment_method",
            "reference_number",
            "proof_document",
            "notes",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "notes": forms.Textarea(attrs={"rows": 2}),
        }

    def clean_amount(self):
        # Rule 19
        amount = self.cleaned_data.get("amount")
        if amount is not None and amount <= 0:
            raise forms.ValidationError("Expense amount must be greater than zero.")
        return amount

    def clean_category(self):
        # Rule 19
        category = self.cleaned_data.get("category")
        if not category:
            raise forms.ValidationError("An expense category is required.")
        if not category.active:
            raise forms.ValidationError(
                "The selected expense category is inactive. "
                "Please choose an active category."
            )
        return category

    def clean(self):
        cd = super().clean()
        amount = cd.get("amount")
        proof = cd.get("proof_document")
        settings = Settings.load()

        if amount is not None and amount > settings.expense_approval_threshold:
            # Rule 26 — mandatory proof for above-threshold expenses
            if not proof:
                raise forms.ValidationError(
                    f"A proof document is required for expenses above "
                    f"{settings.expense_approval_threshold} "
                    f"{settings.operating_currency}. "
                    "Please attach a receipt, invoice, or payment confirmation."
                )
        return cd

    @property
    def requires_approval(self):
        """
        Rule 20 — True when the expense amount exceeds the approval threshold.
        Call after is_valid() to decide the initial status ('draft' vs direct 'validated').
        """
        amount = self.cleaned_data.get("amount")
        if amount is None:
            return False
        return amount > Settings.load().expense_approval_threshold


class ExpenseApprovalForm(forms.ModelForm):
    """
    Form used by Administrator / Manager to approve or reject an expense.
    Rule 20 — only above-threshold expenses appear in the approval queue.
    Spec §11.4 — rejection must include a reason.
    """

    class Meta:
        model = Expense
        fields = ["status", "rejection_reason"]
        widgets = {"rejection_reason": forms.Textarea(attrs={"rows": 3})}

    def clean(self):
        cd = super().clean()
        status = cd.get("status")
        reason = cd.get("rejection_reason", "").strip()

        if status == "rejected" and not reason:
            raise forms.ValidationError(
                "A rejection reason is required when declining an expense. "
                "The submitting user will be notified with this explanation."
            )
        return cd
