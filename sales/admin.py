"""
Sales admin: ClientDeliveryNote, ClientInvoice, ClientPayment, SalesReceipt.

Spec §9/§10/§19:
  - Only Admin/Accountant can cancel dispatched/issued documents (Rule 21).
  - Invoices can only be created from dispatched delivery notes (Rule 10).
  - Paid invoices cannot be cancelled (Rule 13).
  - SalesReceipt is read-only and immutable (Rule 33).
"""

from django.contrib import admin
from django.utils import timezone
from django.utils.html import format_html
from django.contrib import messages
from .models import (
    ClientDeliveryNote,
    ClientDeliveryNoteLine,
    ClientInvoice,
    ClientInvoiceLine,
    ClientPayment,
    SalesReceipt,
)


def _is_admin(user):
    return user.is_superuser or (
        hasattr(user, "profile") and user.profile.is_administrator()
    )


def _is_admin_or_accountant(user):
    return _is_admin(user) or (
        hasattr(user, "profile") and user.profile.is_accountant()
    )


# ── ClientDeliveryNote ────────────────────────────────────────────────────────


class ClientDeliveryNoteLineInline(admin.TabularInline):
    model = ClientDeliveryNoteLine
    extra = 1
    fields = (
        "product",
        "description",
        "quantity",
        "unit_of_measure",
        "unit_price",
        "discount_amount",
        "total_line_value",
        "batch_number",
    )
    readonly_fields = ("total_line_value",)
    autocomplete_fields = ("product",)

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.status in ("dispatched", "delivered", "invoiced", "cancelled"):
            return [f.name for f in ClientDeliveryNoteLine._meta.fields]
        return ("total_line_value",)


@admin.register(ClientDeliveryNote)
class ClientDeliveryNoteAdmin(admin.ModelAdmin):
    list_display = (
        "note_number",
        "client",
        "delivery_date",
        "total_value",
        "status_badge",
        "is_return",
        "dispatched_by",
        "created_by",
    )
    list_filter = (
        "status",
        "is_return",
        ("delivery_date", admin.DateFieldListFilter),
    )
    search_fields = (
        "note_number",
        "client__name",
        "client__code",
        "client_purchase_order",
    )
    date_hierarchy = "delivery_date"
    readonly_fields = ("created_at", "updated_at", "dispatched_at", "total_value")
    autocomplete_fields = ("client",)
    inlines = (ClientDeliveryNoteLineInline,)
    actions = ("action_confirm", "action_dispatch", "action_cancel")

    fieldsets = (
        (
            "Note",
            {
                "fields": (
                    "note_number",
                    "client",
                    "delivery_date",
                    "client_purchase_order",
                    "total_value",
                    "status",
                    "is_return",
                )
            },
        ),
        (
            "Dispatch",
            {"fields": ("dispatched_by", "dispatched_at"), "classes": ("collapse",)},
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
            "dispatched": "#fd7e14",
            "delivered": "#20c997",
            "invoiced": "#28a745",
            "cancelled": "#dc3545",
        }
        colour = colours.get(obj.status, "#6c757d")
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 6px;border-radius:3px;font-size:0.8em">{}</span>',
            colour,
            obj.get_status_display(),
        )

    @admin.action(description="📋 Confirm selected delivery notes")
    def action_confirm(self, request, queryset):
        updated = queryset.filter(status="draft").update(status="confirmed")
        self.message_user(request, f"{updated} note(s) confirmed.")

    @admin.action(description="🚚 Dispatch selected delivery notes")
    def action_dispatch(self, request, queryset):
        dispatched = 0
        for note in queryset.filter(status="confirmed"):
            note.status = "dispatched"
            note.dispatched_by = request.user
            note.dispatched_at = timezone.now()
            note.save()
            dispatched += 1
        self.message_user(request, f"{dispatched} note(s) dispatched.")

    @admin.action(description="❌ Cancel selected delivery notes (Admin only)")
    def action_cancel(self, request, queryset):
        if not _is_admin(request.user):
            self.message_user(
                request,
                "Only Administrators can cancel delivery notes.",
                messages.ERROR,
            )
            return
        cancelled = queryset.exclude(status="cancelled").update(status="cancelled")
        self.message_user(request, f"{cancelled} note(s) cancelled.")

    def get_readonly_fields(self, request, obj=None):
        ro = list(self.readonly_fields)
        if (
            obj
            and obj.status in ("dispatched", "delivered", "invoiced")
            and not _is_admin(request.user)
        ):
            ro += ["note_number", "client", "delivery_date", "status"]
        return ro

    def has_delete_permission(self, request, obj=None):
        return _is_admin(request.user)


# ── ClientInvoice ─────────────────────────────────────────────────────────────


class ClientInvoiceLineInline(admin.TabularInline):
    model = ClientInvoiceLine
    extra = 1
    fields = (
        "product",
        "description",
        "quantity",
        "unit_of_measure",
        "unit_price",
        "discount_amount",
        "line_total",
    )
    readonly_fields = ("line_total",)
    autocomplete_fields = ("product",)

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.status in ("issued", "partially_paid", "paid", "cancelled"):
            return [f.name for f in ClientInvoiceLine._meta.fields]
        return ("line_total",)


@admin.register(ClientInvoice)
class ClientInvoiceAdmin(admin.ModelAdmin):
    list_display = (
        "invoice_number",
        "client",
        "invoice_date",
        "due_date",
        "total_amount_due",
        "amount_paid",
        "balance_due",
        "status_badge",
        "created_by",
    )
    list_filter = ("status", ("invoice_date", admin.DateFieldListFilter))
    search_fields = ("invoice_number", "client__name")
    date_hierarchy = "invoice_date"
    readonly_fields = ("created_at", "updated_at", "amount_paid", "balance_due")
    autocomplete_fields = ("client",)
    filter_horizontal = ("delivery_notes",)
    inlines = (ClientInvoiceLineInline,)
    actions = ("action_issue", "action_cancel")

    fieldsets = (
        (
            "Invoice",
            {
                "fields": (
                    "invoice_number",
                    "client",
                    "invoice_date",
                    "due_date",
                    "status",
                )
            },
        ),
        (
            "Amounts",
            {
                "fields": (
                    "subtotal",
                    "tax_rate",
                    "tax_amount",
                    "discount_total",
                    "total_amount_due",
                    "amount_paid",
                    "balance_due",
                )
            },
        ),
        ("Linked Deliveries", {"fields": ("delivery_notes",)}),
        (
            "Other",
            {"fields": ("payment_instructions", "notes"), "classes": ("collapse",)},
        ),
        (
            "Audit",
            {
                "fields": ("created_by", "created_at", "updated_at"),
                "classes": ("collapse",),
            },
        ),
    )

    @admin.display(description="Status")
    def status_badge(self, obj):
        colours = {
            "draft": "#6c757d",
            "issued": "#007bff",
            "partially_paid": "#fd7e14",
            "paid": "#28a745",
            "cancelled": "#dc3545",
        }
        colour = colours.get(obj.status, "#6c757d")
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 6px;border-radius:3px;font-size:0.8em">{}</span>',
            colour,
            obj.get_status_display(),
        )

    @admin.action(description="📄 Issue selected invoices")
    def action_issue(self, request, queryset):
        if not _is_admin_or_accountant(request.user):
            self.message_user(
                request,
                "Only Accountants or Administrators can issue invoices.",
                messages.ERROR,
            )
            return
        issued = queryset.filter(status="draft").update(status="issued")
        self.message_user(request, f"{issued} invoice(s) issued.")

    @admin.action(description="❌ Cancel selected invoices (Admin only)")
    def action_cancel(self, request, queryset):
        if not _is_admin(request.user):
            self.message_user(
                request, "Only Administrators can cancel invoices.", messages.ERROR
            )
            return
        # Rule 13: paid invoices cannot be cancelled
        blocked = queryset.filter(status="paid").count()
        cancelled = queryset.exclude(status__in=("paid", "cancelled")).update(
            status="cancelled"
        )
        if cancelled:
            self.message_user(request, f"{cancelled} invoice(s) cancelled.")
        if blocked:
            self.message_user(
                request,
                f"{blocked} paid invoice(s) skipped — paid invoices cannot be cancelled.",
                messages.WARNING,
            )

    def has_delete_permission(self, request, obj=None):
        return _is_admin(request.user)


# ── ClientPayment ─────────────────────────────────────────────────────────────


@admin.register(ClientPayment)
class ClientPaymentAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "invoice",
        "payment_date",
        "amount_paid",
        "payment_method",
        "status",
        "created_by",
    )
    list_filter = (
        "status",
        "payment_method",
        ("payment_date", admin.DateFieldListFilter),
    )
    search_fields = ("invoice__invoice_number", "reference", "created_by__username")
    readonly_fields = ("created_at",)
    autocomplete_fields = ("invoice",)
    actions = ("action_apply",)

    fieldsets = (
        (
            "Payment",
            {"fields": ("invoice", "payment_date", "amount_paid", "payment_method")},
        ),
        ("Reference", {"fields": ("reference", "proof_document", "notes")}),
        ("Status", {"fields": ("status",)}),
        ("Audit", {"fields": ("created_by", "created_at"), "classes": ("collapse",)}),
    )

    @admin.action(description="✅ Apply selected payments")
    def action_apply(self, request, queryset):
        if not _is_admin_or_accountant(request.user):
            self.message_user(
                request,
                "Only Accountants or Administrators can apply payments.",
                messages.ERROR,
            )
            return
        applied = 0
        for pmt in queryset.filter(status="draft"):
            pmt.status = "applied"
            pmt.save()
            applied += 1
        self.message_user(request, f"{applied} payment(s) applied.")

    def has_delete_permission(self, request, obj=None):
        return _is_admin(request.user)


# ── SalesReceipt (read-only) ──────────────────────────────────────────────────


@admin.register(SalesReceipt)
class SalesReceiptAdmin(admin.ModelAdmin):
    list_display = (
        "receipt_number",
        "client",
        "receipt_date",
        "total_amount_received",
        "payment_method",
        "status",
    )
    list_filter = (
        "status",
        "payment_method",
        ("receipt_date", admin.DateFieldListFilter),
    )
    search_fields = ("receipt_number", "client__name", "payment_reference")
    date_hierarchy = "receipt_date"
    readonly_fields = [f.name for f in SalesReceipt._meta.fields]

    # Rule 33: receipts are immutable
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
