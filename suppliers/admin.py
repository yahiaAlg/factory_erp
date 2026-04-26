"""
Suppliers admin: Supplier, SupplierDeliveryNote, SupplierInvoice,
SupplierPayment, SupplierAccountPayment, SupplierAccountPaymentAllocation, PurchaseReceipt.

Spec §3/§4/§16/§19:
  - Only Admin can cancel validated delivery notes (Rule 21).
  - Receipts are read-only and immutable (Rule 33).
  - FIFO settlement allocations visible inline.
"""

from django.contrib import admin
from django.utils import timezone
from django.utils.html import format_html
from django.contrib import messages
from .models import (
    Supplier,
    SupplierDeliveryNote,
    SupplierDeliveryNoteLine,
    SupplierInvoice,
    SupplierPayment,
    SupplierAccountPayment,
    SupplierAccountPaymentAllocation,
    PurchaseReceipt,
)


def _is_admin(user):
    return user.is_superuser or (
        hasattr(user, "profile") and user.profile.is_administrator()
    )


# ── Supplier ──────────────────────────────────────────────────────────────────


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "name",
        "contact_person",
        "phone",
        "email",
        "currency",
        "payment_terms_days",
        "total_outstanding_debt",
        "status",
    )
    list_filter = ("status", "currency")
    search_fields = (
        "name",
        "code",
        "contact_person",
        "email",
        "tax_registration_number",
    )
    readonly_fields = ("created_at", "updated_at")
    fieldsets = (
        ("Identity", {"fields": ("name", "code", "status")}),
        ("Contact", {"fields": ("contact_person", "phone", "email", "address")}),
        (
            "Commercial",
            {"fields": ("tax_registration_number", "currency", "payment_terms_days")},
        ),
        ("Notes", {"fields": ("notes",)}),
        (
            "Timestamps",
            {"fields": ("created_at", "updated_at"), "classes": ("collapse",)},
        ),
    )

    def has_delete_permission(self, request, obj=None):
        return _is_admin(request.user)


# ── SupplierDeliveryNote ──────────────────────────────────────────────────────


class SupplierDeliveryNoteLineInline(admin.TabularInline):
    model = SupplierDeliveryNoteLine
    extra = 1
    fields = (
        "raw_material",
        "description",
        "quantity_received",
        "unit_of_measure",
        "unit_price",
        "total_line_value",
        "batch_number",
        "expiry_date",
        "damaged_flag",
    )
    readonly_fields = ("total_line_value",)
    autocomplete_fields = ("raw_material",)

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.status == "validated":
            return [f.name for f in SupplierDeliveryNoteLine._meta.fields]
        return ("total_line_value",)


@admin.register(SupplierDeliveryNote)
class SupplierDeliveryNoteAdmin(admin.ModelAdmin):
    list_display = (
        "note_number",
        "supplier",
        "delivery_date",
        "total_value",
        "status_badge",
        "created_by",
        "validated_by",
    )
    list_filter = ("status", ("delivery_date", admin.DateFieldListFilter))
    search_fields = ("note_number", "supplier__name", "supplier__code")
    date_hierarchy = "delivery_date"
    readonly_fields = (
        "created_at",
        "updated_at",
        "validated_at",
        "cancelled_at",
        "total_value",
    )
    autocomplete_fields = ("supplier",)
    inlines = (SupplierDeliveryNoteLineInline,)
    actions = ("action_validate", "action_cancel")

    fieldsets = (
        (
            "Note",
            {
                "fields": (
                    "note_number",
                    "supplier",
                    "delivery_date",
                    "total_value",
                    "status",
                )
            },
        ),
        (
            "Validation",
            {
                "fields": ("validated_by", "validated_at"),
                "classes": ("collapse",),
            },
        ),
        (
            "Cancellation",
            {
                "fields": ("cancelled_by", "cancelled_at"),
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
        colours = {"draft": "#fd7e14", "validated": "#28a745", "cancelled": "#dc3545"}
        colour = colours.get(obj.status, "#6c757d")
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 6px;border-radius:3px;font-size:0.8em">{}</span>',
            colour,
            obj.get_status_display(),
        )

    @admin.action(description="✅ Validate selected delivery notes")
    def action_validate(self, request, queryset):
        validated = 0
        for note in queryset.filter(status="draft"):
            note.status = "validated"
            note.validated_by = request.user
            note.validated_at = timezone.now()
            note.save()
            validated += 1
        self.message_user(request, f"{validated} delivery note(s) validated.")

    @admin.action(description="❌ Cancel selected delivery notes (Admin only)")
    def action_cancel(self, request, queryset):
        # Rule 21: only Admin can cancel validated notes
        if not _is_admin(request.user):
            self.message_user(
                request,
                "Only Administrators can cancel validated delivery notes.",
                messages.ERROR,
            )
            return
        cancelled = 0
        for note in queryset.exclude(status="cancelled"):
            note.status = "cancelled"
            note.cancelled_by = request.user
            note.cancelled_at = timezone.now()
            note.save()
            cancelled += 1
        self.message_user(request, f"{cancelled} delivery note(s) cancelled.")

    def get_readonly_fields(self, request, obj=None):
        ro = list(self.readonly_fields)
        if (
            obj
            and obj.status in ("validated", "cancelled")
            and not _is_admin(request.user)
        ):
            ro += ["note_number", "supplier", "delivery_date", "status"]
        return ro

    def has_delete_permission(self, request, obj=None):
        return _is_admin(request.user)


# ── SupplierInvoice ───────────────────────────────────────────────────────────


@admin.register(SupplierInvoice)
class SupplierInvoiceAdmin(admin.ModelAdmin):
    list_display = (
        "invoice_number",
        "supplier",
        "invoice_date",
        "due_date",
        "total_amount",
        "balance_due",
        "status_badge",
        "created_by",
    )
    list_filter = ("status", ("invoice_date", admin.DateFieldListFilter))
    search_fields = ("invoice_number", "supplier__name")
    date_hierarchy = "invoice_date"
    readonly_fields = ("created_at", "updated_at", "balance_due")
    autocomplete_fields = ("supplier",)
    filter_horizontal = ("delivery_notes",)

    fieldsets = (
        (
            "Invoice",
            {
                "fields": (
                    "invoice_number",
                    "supplier",
                    "invoice_date",
                    "due_date",
                    "status",
                )
            },
        ),
        (
            "Amounts",
            {"fields": ("subtotal", "tax_amount", "total_amount", "balance_due")},
        ),
        ("Linked Deliveries", {"fields": ("delivery_notes",)}),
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

    def has_delete_permission(self, request, obj=None):
        return _is_admin(request.user)


# ── SupplierPayment (Mode 1) ──────────────────────────────────────────────────


@admin.register(SupplierPayment)
class SupplierPaymentAdmin(admin.ModelAdmin):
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
        applied = 0
        for pmt in queryset.filter(status="draft"):
            pmt.status = "applied"
            pmt.save()
            applied += 1
        self.message_user(request, f"{applied} payment(s) applied.")

    def has_delete_permission(self, request, obj=None):
        return _is_admin(request.user)


# ── SupplierAccountPayment + Allocations (Mode 2 FIFO) ───────────────────────


class AllocationInline(admin.TabularInline):
    model = SupplierAccountPaymentAllocation
    extra = 1
    fields = ("invoice", "amount_applied")
    autocomplete_fields = ("invoice",)

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.status in ("applied", "cancelled"):
            return ("invoice", "amount_applied")
        return ()


@admin.register(SupplierAccountPayment)
class SupplierAccountPaymentAdmin(admin.ModelAdmin):
    list_display = (
        "payment_number",
        "supplier",
        "payment_date",
        "total_amount",
        "payment_method",
        "status",
        "applied_at",
        "created_by",
    )
    list_filter = (
        "status",
        "payment_method",
        ("payment_date", admin.DateFieldListFilter),
    )
    search_fields = ("payment_number", "supplier__name", "bank_reference")
    date_hierarchy = "payment_date"
    readonly_fields = ("created_at", "applied_at")
    autocomplete_fields = ("supplier",)
    inlines = (AllocationInline,)
    actions = ("action_apply",)

    fieldsets = (
        (
            "Payment",
            {
                "fields": (
                    "payment_number",
                    "supplier",
                    "payment_date",
                    "total_amount",
                    "payment_method",
                )
            },
        ),
        ("Reference", {"fields": ("bank_reference", "proof_document", "notes")}),
        ("Status", {"fields": ("status", "applied_at")}),
        ("Audit", {"fields": ("created_by", "created_at"), "classes": ("collapse",)}),
    )

    @admin.action(description="✅ Apply selected FIFO settlements")
    def action_apply(self, request, queryset):
        applied = 0
        for pmt in queryset.filter(status="draft"):
            pmt.status = "applied"
            pmt.save()
            applied += 1
        self.message_user(request, f"{applied} FIFO settlement(s) applied.")

    def has_delete_permission(self, request, obj=None):
        return _is_admin(request.user)


# ── PurchaseReceipt (read-only) ───────────────────────────────────────────────


@admin.register(PurchaseReceipt)
class PurchaseReceiptAdmin(admin.ModelAdmin):
    list_display = (
        "receipt_number",
        "supplier",
        "receipt_date",
        "total_amount_paid",
        "payment_method",
        "status",
    )
    list_filter = (
        "status",
        "payment_method",
        ("receipt_date", admin.DateFieldListFilter),
    )
    search_fields = ("receipt_number", "supplier__name", "bank_reference")
    date_hierarchy = "receipt_date"
    readonly_fields = [f.name for f in PurchaseReceipt._meta.fields]

    # Rule 33: receipts are immutable
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
