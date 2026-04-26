"""
Expenses admin: ExpenseCategory, Expense.

Spec §11:
  - Expenses below threshold → auto-validated on entry.
  - Expenses above threshold → Draft; require Admin/Manager approval (Rule 20).
  - Proof document mandatory above threshold; absence flagged below (Rule 26).
  - Rejection must include a reason.
"""

from django.contrib import admin
from django.utils import timezone
from django.utils.html import format_html
from django.contrib import messages
from .models import ExpenseCategory, Expense
from core.models import Settings


def _is_admin_or_manager(user):
    return user.is_superuser or (
        hasattr(user, "profile") and user.profile.role in ("administrator", "manager")
    )


# ── ExpenseCategory ───────────────────────────────────────────────────────────


@admin.register(ExpenseCategory)
class ExpenseCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "active", "created_at")
    list_filter = ("active",)
    search_fields = ("name",)
    readonly_fields = ("created_at",)

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser or (
            hasattr(request.user, "profile") and request.user.profile.is_administrator()
        )


# ── Expense ───────────────────────────────────────────────────────────────────


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = (
        "expense_date",
        "category",
        "description_short",
        "amount",
        "currency",
        "payment_method",
        "status_badge",
        "has_proof",
        "created_by",
    )
    list_filter = (
        "status",
        "category",
        "payment_method",
        "currency",
        ("expense_date", admin.DateFieldListFilter),
    )
    search_fields = (
        "description",
        "supplier_payee",
        "reference_number",
        "created_by__username",
    )
    date_hierarchy = "expense_date"
    readonly_fields = ("created_at", "updated_at", "approved_at")
    autocomplete_fields = ("category",)
    actions = ("action_approve", "action_reject")

    fieldsets = (
        (
            "Expense",
            {
                "fields": (
                    "expense_date",
                    "category",
                    "description",
                    "amount",
                    "currency",
                )
            },
        ),
        (
            "Payment",
            {
                "fields": (
                    "payment_method",
                    "supplier_payee",
                    "reference_number",
                    "proof_document",
                )
            },
        ),
        ("Status", {"fields": ("status", "rejection_reason")}),
        (
            "Approval",
            {
                "fields": ("approved_by", "approved_at"),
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

    # ── Helpers ───────────────────────────────────────────────────────────────

    @admin.display(description="Description")
    def description_short(self, obj):
        return (
            obj.description[:60] + "…" if len(obj.description) > 60 else obj.description
        )

    @admin.display(description="Status")
    def status_badge(self, obj):
        colours = {
            "draft": "#fd7e14",
            "validated": "#28a745",
            "rejected": "#dc3545",
        }
        colour = colours.get(obj.status, "#6c757d")
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 6px;border-radius:3px;'
            'font-size:0.8em">{}</span>',
            colour,
            obj.get_status_display(),
        )

    @admin.display(description="Proof", boolean=True)
    def has_proof(self, obj):
        return bool(obj.proof_document)

    # ── Actions ───────────────────────────────────────────────────────────────

    @admin.action(description="✅ Approve selected expenses")
    def action_approve(self, request, queryset):
        if not _is_admin_or_manager(request.user):
            self.message_user(
                request,
                "Only Administrators or Managers can approve expenses.",
                messages.ERROR,
            )
            return
        threshold = Settings.load().expense_approval_threshold
        approved = 0
        skipped = 0
        for exp in queryset.filter(status="draft"):
            if exp.amount > threshold and not exp.proof_document:
                # Rule 26: block approval above threshold without proof
                skipped += 1
                continue
            exp.status = "validated"
            exp.approved_by = request.user
            exp.approved_at = timezone.now()
            exp.save(update_fields=["status", "approved_by", "approved_at"])
            approved += 1
        if approved:
            self.message_user(request, f"{approved} expense(s) approved.")
        if skipped:
            self.message_user(
                request,
                f"{skipped} expense(s) skipped — proof document required above threshold.",
                messages.WARNING,
            )

    @admin.action(description="❌ Reject selected expenses")
    def action_reject(self, request, queryset):
        if not _is_admin_or_manager(request.user):
            self.message_user(
                request,
                "Only Administrators or Managers can reject expenses.",
                messages.ERROR,
            )
            return
        # NOTE: rejection_reason should be set via the change form; bulk rejection
        # sets status only — the user should edit individual records to add reasons.
        rejected = queryset.filter(status="draft").update(status="rejected")
        self.message_user(
            request,
            f"{rejected} expense(s) rejected. Please edit each record to add a rejection reason.",
            messages.WARNING,
        )

    def get_readonly_fields(self, request, obj=None):
        ro = list(self.readonly_fields)
        if obj and obj.status in ("validated", "rejected"):
            ro += [
                "expense_date",
                "category",
                "amount",
                "currency",
                "payment_method",
                "supplier_payee",
                "reference_number",
            ]
        return ro

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser or (
            hasattr(request.user, "profile") and request.user.profile.is_administrator()
        )
