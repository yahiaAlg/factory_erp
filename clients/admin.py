"""
Clients admin.
Spec §8: Administrators and Sales Staff manage client records.
"""

from django.contrib import admin
from .models import Client


@admin.register(Client)
class ClientAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "name",
        "contact_person",
        "phone",
        "email",
        "currency",
        "payment_terms_days",
        "credit_limit",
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
    ordering = ("name",)
    fieldsets = (
        ("Identity", {"fields": ("name", "code", "status")}),
        ("Contact", {"fields": ("contact_person", "phone", "email")}),
        ("Addresses", {"fields": ("delivery_address", "billing_address")}),
        (
            "Commercial",
            {
                "fields": (
                    "tax_registration_number",
                    "currency",
                    "payment_terms_days",
                    "credit_limit",
                )
            },
        ),
        ("Notes", {"fields": ("notes",)}),
        (
            "Timestamps",
            {"fields": ("created_at", "updated_at"), "classes": ("collapse",)},
        ),
    )

    # Spec §8.3 — Sales Staff can create/edit; only Admin can delete
    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser or (
            hasattr(request.user, "profile") and request.user.profile.is_administrator()
        )
