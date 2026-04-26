"""
Production admin: Formula, FormulaIngredient, ProductionOrder,
ProductionOrderIngredient, ProductionCompletionEntry.

Spec §6:
  - Only Admin can cancel confirmed/in_progress orders (Rule 21).
  - Completed orders cannot be reopened without Administrator action (Rule 16).
  - Partial completion entries are immutable once saved.
"""

from django.contrib import admin
from django.utils.html import format_html
from django.contrib import messages
from .models import (
    Formula,
    FormulaIngredient,
    ProductionOrder,
    ProductionOrderIngredient,
    ProductionCompletionEntry,
)


def _is_admin(user):
    return user.is_superuser or (
        hasattr(user, "profile") and user.profile.is_administrator()
    )


# ── Formula ───────────────────────────────────────────────────────────────────


class FormulaIngredientInline(admin.TabularInline):
    model = FormulaIngredient
    extra = 1
    fields = ("raw_material", "quantity_required", "unit_of_measure", "notes")
    autocomplete_fields = ("raw_material",)


@admin.register(Formula)
class FormulaAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "name",
        "finished_product",
        "output_quantity",
        "output_unit",
        "status",
    )
    list_filter = ("status", "finished_product")
    search_fields = ("name", "code", "finished_product__name")
    readonly_fields = ("created_at", "updated_at")
    autocomplete_fields = ("finished_product",)
    inlines = (FormulaIngredientInline,)
    fieldsets = (
        ("Identity", {"fields": ("name", "code", "finished_product", "status")}),
        ("Output", {"fields": ("output_quantity", "output_unit")}),
        ("Notes", {"fields": ("notes",)}),
        (
            "Timestamps",
            {"fields": ("created_at", "updated_at"), "classes": ("collapse",)},
        ),
    )

    def has_delete_permission(self, request, obj=None):
        return _is_admin(request.user)


# ── ProductionOrder ───────────────────────────────────────────────────────────


class ProductionOrderIngredientInline(admin.TabularInline):
    model = ProductionOrderIngredient
    extra = 0
    fields = ("raw_material", "planned_quantity", "actual_quantity", "notes")
    autocomplete_fields = ("raw_material",)

    def get_readonly_fields(self, request, obj=None):
        # Lock ingredients once the order is completed or cancelled
        if obj and obj.status in ("completed", "cancelled"):
            return ("raw_material", "planned_quantity", "actual_quantity", "notes")
        return ()


class ProductionCompletionEntryInline(admin.TabularInline):
    model = ProductionCompletionEntry
    extra = 0
    fields = (
        "recorded_at",
        "quantity_produced",
        "rejected_quantity",
        "recorded_by",
        "notes",
    )
    readonly_fields = ("recorded_at",)

    def has_change_permission(self, request, obj=None):
        # Spec §6.3.7: partial entries are immutable once recorded
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ProductionOrder)
class ProductionOrderAdmin(admin.ModelAdmin):
    list_display = (
        "order_number",
        "product",
        "formula",
        "planned_quantity",
        "status_badge",
        "priority",
        "planned_start_date",
        "created_by",
    )
    list_filter = (
        "status",
        "priority",
        ("planned_start_date", admin.DateFieldListFilter),
    )
    search_fields = ("order_number", "product__name", "formula__name")
    readonly_fields = ("created_at", "updated_at")
    date_hierarchy = "planned_start_date"
    autocomplete_fields = ("product", "formula")
    inlines = (ProductionOrderIngredientInline, ProductionCompletionEntryInline)
    actions = ("action_cancel_orders",)

    fieldsets = (
        (
            "Order",
            {"fields": ("order_number", "product", "formula", "priority", "status")},
        ),
        (
            "Schedule",
            {"fields": ("planned_quantity", "planned_start_date", "planned_end_date")},
        ),
        (
            "Completion",
            {
                "fields": (
                    "actual_quantity_produced",
                    "rejected_quantity",
                    "completion_date",
                    "completion_notes",
                    "completed_by",
                ),
                "classes": ("collapse",),
            },
        ),
        (
            "Audit",
            {
                "fields": ("created_by", "created_at", "updated_at", "notes"),
                "classes": ("collapse",),
            },
        ),
    )

    @admin.display(description="Status")
    def status_badge(self, obj):
        colours = {
            "draft": "#6c757d",
            "confirmed": "#007bff",
            "in_progress": "#fd7e14",
            "completed": "#28a745",
            "cancelled": "#dc3545",
        }
        colour = colours.get(obj.status, "#6c757d")
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 6px;border-radius:3px;'
            'font-size:0.8em">{}</span>',
            colour,
            obj.get_status_display(),
        )

    @admin.action(description="❌ Cancel selected production orders (Admin only)")
    def action_cancel_orders(self, request, queryset):
        if not _is_admin(request.user):
            self.message_user(
                request,
                "Only Administrators can cancel production orders.",
                messages.ERROR,
            )
            return
        cancelled = 0
        for order in queryset.filter(status__in=("confirmed", "in_progress")):
            order.status = "cancelled"
            order.save()
            cancelled += 1
        self.message_user(request, f"{cancelled} order(s) cancelled.")

    def get_readonly_fields(self, request, obj=None):
        ro = list(self.readonly_fields)
        if obj and obj.status == "completed" and not _is_admin(request.user):
            # Rule 16: completed orders cannot be reopened without Admin
            ro += ["status"]
        if obj and obj.status in ("completed", "cancelled"):
            ro += ["order_number", "product", "formula", "planned_quantity"]
        return ro

    def has_delete_permission(self, request, obj=None):
        return _is_admin(request.user)


@admin.register(ProductionCompletionEntry)
class ProductionCompletionEntryAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "production_order",
        "quantity_produced",
        "rejected_quantity",
        "recorded_by",
        "recorded_at",
    )
    list_filter = (("recorded_at", admin.DateFieldListFilter),)
    search_fields = ("production_order__order_number", "recorded_by__username")
    readonly_fields = [f.name for f in ProductionCompletionEntry._meta.fields]

    def has_add_permission(self, request):
        # Entries are created through the production order workflow, not directly
        return _is_admin(request.user)

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
