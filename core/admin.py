"""
Core admin: CompanyInformation (singleton), Settings (singleton), Profile, DocumentAttachment.
"""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User
from django.utils.html import format_html
from .models import CompanyInformation, Settings, Profile, DocumentAttachment


# ── Singleton guards ──────────────────────────────────────────────────────────


class SingletonAdmin(admin.ModelAdmin):
    """Prevents creating a second record for singleton models."""

    def has_add_permission(self, request):
        return not self.model.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


# ── CompanyInformation ────────────────────────────────────────────────────────


@admin.register(CompanyInformation)
class CompanyInformationAdmin(SingletonAdmin):
    fieldsets = (
        ("Identity", {"fields": ("company_name", "logo", "tax_registration_number")}),
        ("Contact", {"fields": ("address", "phone", "email")}),
        ("Banking", {"fields": ("bank_account_details",)}),
    )


# ── Settings ──────────────────────────────────────────────────────────────────


@admin.register(Settings)
class SettingsAdmin(SingletonAdmin):
    fieldsets = (
        ("Currency & Tax", {"fields": ("operating_currency", "default_tax_rate")}),
        (
            "Approval Thresholds",
            {
                "fields": (
                    "expense_approval_threshold",
                    "stock_adjustment_threshold",
                    "high_value_delivery_threshold",
                )
            },
        ),
        (
            "Production Tolerances (%)",
            {
                "fields": (
                    "production_overconsumption_tolerance_percent",
                    "production_underyield_tolerance_percent",
                    "production_reject_tolerance_percent",
                )
            },
        ),
        (
            "Other",
            {"fields": ("default_payment_terms_days", "low_stock_alert_enabled")},
        ),
    )


# ── Profile inline on User ────────────────────────────────────────────────────


class ProfileInline(admin.StackedInline):
    model = Profile
    can_delete = False
    verbose_name_plural = "Role & Profile"
    fields = ("role", "phone", "department")


class UserAdmin(BaseUserAdmin):
    inlines = (ProfileInline,)
    list_display = (
        "username",
        "get_full_name",
        "email",
        "get_role",
        "is_active",
        "last_login",
    )
    list_filter = ("is_active", "profile__role")

    @admin.display(description="Role")
    def get_role(self, obj):
        try:
            return obj.profile.get_role_display()
        except Profile.DoesNotExist:
            return "—"


admin.site.unregister(User)
admin.site.register(User, UserAdmin)


# ── Profile (standalone) ──────────────────────────────────────────────────────


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "role", "phone", "department", "created_at")
    list_filter = ("role",)
    search_fields = (
        "user__username",
        "user__first_name",
        "user__last_name",
        "department",
    )
    readonly_fields = ("created_at", "updated_at")
    autocomplete_fields = ("user",)


# ── DocumentAttachment ────────────────────────────────────────────────────────


@admin.register(DocumentAttachment)
class DocumentAttachmentAdmin(admin.ModelAdmin):
    list_display = (
        "filename",
        "content_type",
        "object_id",
        "uploaded_by",
        "uploaded_at",
        "description",
    )
    list_filter = ("content_type", ("uploaded_at", admin.DateFieldListFilter))
    search_fields = ("filename", "description", "uploaded_by__username")
    readonly_fields = ("uploaded_at", "content_object_link")
    date_hierarchy = "uploaded_at"

    @admin.display(description="Linked record")
    def content_object_link(self, obj):
        try:
            return str(obj.content_object)
        except Exception:
            return f"{obj.content_type} #{obj.object_id}"

    # Spec Rule 27: only Admins can delete attachments, and deletion is itself logged.
    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser or (
            hasattr(request.user, "profile") and request.user.profile.is_administrator()
        )
