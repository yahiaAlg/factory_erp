"""
AuditLogs admin — read-only; Administrators only.
Spec §18: Audit Logs are immutable; only Administrators can view the monitoring dashboard.
"""

from django.contrib import admin
from django.utils.html import format_html
from .models import AuditLog


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    # ── Display ───────────────────────────────────────────────────────────────
    list_display = (
        "timestamp",
        "event_type_badge",
        "module",
        "record_reference",
        "user",
        "action_taken_short",
        "proof_document",
        "ip_address",
    )
    list_filter = (
        "event_type",
        "module",
        "proof_document",
        ("timestamp", admin.DateFieldListFilter),
    )
    search_fields = ("record_reference", "action_taken", "user__username", "module")
    date_hierarchy = "timestamp"
    ordering = ("-timestamp",)
    show_full_result_count = False  # perf: audit table can be huge

    # ── Detail view ───────────────────────────────────────────────────────────
    readonly_fields = (
        "timestamp",
        "user",
        "event_type",
        "module",
        "record_reference",
        "action_taken",
        "previous_value",
        "new_value",
        "proof_document",
        "ip_address",
    )
    fieldsets = (
        (
            "Event",
            {"fields": ("timestamp", "event_type", "module", "record_reference")},
        ),
        ("Actor", {"fields": ("user", "ip_address")}),
        ("Detail", {"fields": ("action_taken", "previous_value", "new_value")}),
        ("Proof", {"fields": ("proof_document",)}),
    )

    # ── Permissions — read-only for everyone; write blocked entirely ──────────
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_module_perms(self, request, app_label):
        return request.user.is_superuser or (
            hasattr(request.user, "profile") and request.user.profile.is_administrator()
        )

    # ── Custom display helpers ────────────────────────────────────────────────
    @admin.display(description="Action")
    def action_taken_short(self, obj):
        return (
            obj.action_taken[:80] + "…"
            if len(obj.action_taken) > 80
            else obj.action_taken
        )

    _BADGE_COLOURS = {
        "login": "#28a745",
        "logout": "#6c757d",
        "failed_login": "#dc3545",
        "cancelled": "#dc3545",
        "stock_adjustment_rejected": "#dc3545",
        "expense_rejected": "#dc3545",
        "admin_override": "#fd7e14",
        "validated_without_proof": "#ffc107",
        "expense_without_proof": "#ffc107",
        "created": "#007bff",
        "validated": "#28a745",
        "completed": "#28a745",
        "paid": "#28a745",
    }

    @admin.display(description="Event")
    def event_type_badge(self, obj):
        colour = self._BADGE_COLOURS.get(obj.event_type, "#6c757d")
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 6px;border-radius:3px;'
            'font-size:0.8em">{}</span>',
            colour,
            obj.get_event_type_display(),
        )
