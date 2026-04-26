"""
Core forms: CompanyInformation, Settings, Profile (role assignment).
"""

from django import forms
from django.contrib.auth.models import User
from .models import CompanyInformation, Settings, Profile


class CompanyInformationForm(forms.ModelForm):
    class Meta:
        model = CompanyInformation
        fields = [
            "company_name",
            "address",
            "tax_registration_number",
            "phone",
            "email",
            "bank_account_details",
            "logo",
        ]
        widgets = {
            "address": forms.Textarea(attrs={"rows": 3}),
            "bank_account_details": forms.Textarea(attrs={"rows": 3}),
        }


class SettingsForm(forms.ModelForm):
    class Meta:
        model = Settings
        fields = [
            "operating_currency",
            "default_tax_rate",
            "expense_approval_threshold",
            "stock_adjustment_threshold",
            "high_value_delivery_threshold",
            "production_overconsumption_tolerance_percent",
            "production_underyield_tolerance_percent",
            "production_reject_tolerance_percent",
            "default_payment_terms_days",
            "low_stock_alert_enabled",
        ]

    def clean_default_tax_rate(self):
        v = self.cleaned_data["default_tax_rate"]
        if v < 0:
            raise forms.ValidationError("Tax rate cannot be negative.")
        return v

    def clean_expense_approval_threshold(self):
        v = self.cleaned_data["expense_approval_threshold"]
        if v < 0:
            raise forms.ValidationError("Threshold cannot be negative.")
        return v

    def clean_stock_adjustment_threshold(self):
        v = self.cleaned_data["stock_adjustment_threshold"]
        if v < 0:
            raise forms.ValidationError("Threshold cannot be negative.")
        return v

    def clean_high_value_delivery_threshold(self):
        v = self.cleaned_data["high_value_delivery_threshold"]
        if v < 0:
            raise forms.ValidationError("Threshold cannot be negative.")
        return v


class ProfileForm(forms.ModelForm):
    """Used by Administrator to assign / change a user's role (§2, Rule 22)."""

    class Meta:
        model = Profile
        fields = ["role", "phone", "department"]


class UserCreateForm(forms.ModelForm):
    """Create a Django User + auto-attached Profile (via signal)."""

    password1 = forms.CharField(label="Password", widget=forms.PasswordInput)
    password2 = forms.CharField(label="Confirm Password", widget=forms.PasswordInput)
    role = forms.ChoiceField(choices=Profile.ROLE_CHOICES)

    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "email"]

    def clean(self):
        cd = super().clean()
        p1 = cd.get("password1")
        p2 = cd.get("password2")
        if p1 and p2 and p1 != p2:
            raise forms.ValidationError("Passwords do not match.")
        return cd

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password1"])
        if commit:
            user.save()
            # Profile is created by signal; we update role here.
            user.profile.role = self.cleaned_data["role"]
            user.profile.save()
        return user
