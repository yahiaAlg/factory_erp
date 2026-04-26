"""
Inventory admin: RawMaterial, FinishedProduct, StockAdjustment, StockMovement.

Spec §5 / §7:
  - Adjustments above the threshold require Administrator approval.
  - StockMovement is read-only (Rule 22).
  - Low-stock indicator on list views.
"""

from django.contrib import admin
from django.utils import timezone
from django.utils.html import format_html, mark_safe
from django.contrib import messages
from .models import RawMaterial, FinishedProduct, StockAdjustment, StockMovement


def _is_admin(user):
    return user.is_superuser or (
        hasattr(user, "profile") and user.profile.is_administrator()
    )


def _is_admin_or_storekeeper(user):
    return _is_admin(user) or (
        hasattr(user, "profile") and user.profile.is_storekeeper()
    )


# ── RawMaterial ───────────────────────────────────────────────────────────────


@admin.register(RawMaterial)
class RawMaterialAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "name",
        "category",
        "unit_of_measure",
        "current_stock",
        "minimum_stock_level",
        "stock_health",
        "status",
    )
    list_filter = ("status", "category")
    search_fields = ("name", "code", "category")
    readonly_fields = ("created_at", "updated_at")
    fieldsets = (
        (
            "Identity",
            {"fields": ("name", "code", "category", "unit_of_measure", "status")},
        ),
        ("Stock", {"fields": ("current_stock", "minimum_stock_level")}),
        ("Notes", {"fields": ("notes",)}),
        (
            "Timestamps",
            {"fields": ("created_at", "updated_at"), "classes": ("collapse",)},
        ),
    )

    @admin.display(description="Stock Health")
    def stock_health(self, obj):
        if obj.current_stock <= obj.minimum_stock_level:
            return mark_safe(
                '<span style="color:#dc3545;font-weight:bold">⚠ Low</span>'
            )
        return mark_safe('<span style="color:#28a745">✓ OK</span>')

    def has_delete_permission(self, request, obj=None):
        return _is_admin(request.user)


# ── FinishedProduct ───────────────────────────────────────────────────────────


@admin.register(FinishedProduct)
class FinishedProductAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "name",
        "category",
        "unit_of_measure",
        "sales_price",
        "current_stock",
        "minimum_stock_level",
        "stock_health",
        "status",
    )
    list_filter = ("status", "category")
    search_fields = ("name", "code", "category")
    readonly_fields = ("created_at", "updated_at")
    fieldsets = (
        (
            "Identity",
            {"fields": ("name", "code", "category", "unit_of_measure", "status")},
        ),
        ("Pricing", {"fields": ("sales_price",)}),
        ("Stock", {"fields": ("current_stock", "minimum_stock_level")}),
        ("Notes", {"fields": ("notes",)}),
        (
            "Timestamps",
            {"fields": ("created_at", "updated_at"), "classes": ("collapse",)},
        ),
    )

    @admin.display(description="Stock Health")
    def stock_health(self, obj):
        if obj.current_stock <= obj.minimum_stock_level:
            return mark_safe(
                '<span style="color:#dc3545;font-weight:bold">⚠ Low</span>'
            )
        return mark_safe('<span style="color:#28a745">✓ OK</span>')

    def has_delete_permission(self, request, obj=None):
        return _is_admin(request.user)


# ── StockAdjustment ───────────────────────────────────────────────────────────


@admin.register(StockAdjustment)
class StockAdjustmentAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "target_type",
        "target_display",
        "adjustment_type",
        "quantity",
        "status",
        "created_by",
        "created_at",
    )
    list_filter = ("status", "target_type", "adjustment_type")
    search_fields = (
        "reason",
        "created_by__username",
        "raw_material__name",
        "finished_product__name",
    )
    readonly_fields = ("created_at", "updated_at", "approved_at")
    date_hierarchy = "created_at"
    actions = ["action_approve", "action_reject"]

    fieldsets = (
        ("Target", {"fields": ("target_type", "raw_material", "finished_product")}),
        (
            "Adjustment",
            {"fields": ("adjustment_type", "quantity", "reason", "proof_document")},
        ),
        ("Status", {"fields": ("status", "rejection_reason")}),
        (
            "Approval",
            {"fields": ("approved_by", "approved_at"), "classes": ("collapse",)},
        ),
        (
            "Audit",
            {
                "fields": ("created_by", "created_at", "updated_at"),
                "classes": ("collapse",),
            },
        ),
    )

    @admin.display(description="Target")
    def target_display(self, obj):
        return str(obj.raw_material or obj.finished_product or "—")

    # ── Custom actions ────────────────────────────────────────────────────────

    @admin.action(description="✅ Approve selected adjustments")
    def action_approve(self, request, queryset):
        if not _is_admin(request.user):
            self.message_user(
                request, "Only Administrators can approve adjustments.", messages.ERROR
            )
            return
        approved = 0
        for adj in queryset.filter(status="draft"):
            adj.status = "approved"
            adj.approved_by = request.user
            adj.approved_at = timezone.now()
            adj.save()
            approved += 1
        self.message_user(request, f"{approved} adjustment(s) approved.")

    @admin.action(description="❌ Reject selected adjustments")
    def action_reject(self, request, queryset):
        if not _is_admin(request.user):
            self.message_user(
                request, "Only Administrators can reject adjustments.", messages.ERROR
            )
            return
        rejected = queryset.filter(status="draft").update(status="rejected")
        self.message_user(request, f"{rejected} adjustment(s) rejected.")

    def get_readonly_fields(self, request, obj=None):
        # Lock approved/rejected records; only admin can touch them anyway
        if obj and obj.status in ("approved", "auto_validated", "rejected"):
            return [f.name for f in self.model._meta.fields]
        return self.readonly_fields

    def has_delete_permission(self, request, obj=None):
        return _is_admin(request.user)


# ── StockMovement (read-only ledger) ─────────────────────────────────────────


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = (
        "created_at",
        "movement_type",
        "raw_material",
        "finished_product",
        "quantity",
        "balance_after",
        "reference_document",
        "created_by",
    )
    list_filter = ("movement_type", ("created_at", admin.DateFieldListFilter))
    search_fields = (
        "reference_document",
        "created_by__username",
        "raw_material__name",
        "finished_product__name",
    )
    date_hierarchy = "created_at"
    readonly_fields = [f.name for f in StockMovement._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
