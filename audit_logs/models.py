"""
AuditLogs models.
"""

from django.db import models
from django.contrib.auth.models import User


class AuditLog(models.Model):
    EVENT_TYPE_CHOICES = [
        ("login", "Login"),
        ("logout", "Logout"),
        # ── NEW: spec §18.2 User and Access Events ──────────────────────────
        ("failed_login", "Failed Login"),
        ("role_changed", "Role Changed"),
        ("password_reset", "Password Reset"),
        # ── Document lifecycle ───────────────────────────────────────────────
        ("created", "Created"),
        ("edited", "Edited"),
        ("validated", "Validated"),
        ("confirmed", "Confirmed"),
        ("dispatched", "Dispatched"),
        ("delivered", "Delivered"),
        ("issued", "Issued"),
        ("paid", "Paid"),
        ("cancelled", "Cancelled"),
        ("completed", "Completed"),
        ("in_progress", "In Progress"),
        # ── NEW: spec §18.2 — reopening a completed/validated document ───────
        ("reopened", "Reopened"),
        # ── NEW: spec §6.3.7 partial production ─────────────────────────────
        ("partial_completion", "Partial Completion"),
        # ── Stock ────────────────────────────────────────────────────────────
        ("stock_adjustment_created", "Stock Adjustment Created"),
        ("stock_adjustment_approved", "Stock Adjustment Approved"),
        ("stock_adjustment_rejected", "Stock Adjustment Rejected"),
        # ── NEW: spec §6.3.4 raw material reservation ────────────────────────
        ("stock_reserved", "Stock Reserved"),
        ("stock_reservation_released", "Stock Reservation Released"),
        # ── Expenses ─────────────────────────────────────────────────────────
        ("expense_approved", "Expense Approved"),
        ("expense_rejected", "Expense Rejected"),
        ("expense_without_proof", "Expense Without Proof"),
        # ── Proof documents ──────────────────────────────────────────────────
        ("validated_without_proof", "Validated Without Proof"),
        # ── NEW: spec §18.2 — attaching a proof document ─────────────────────
        ("attachment_uploaded", "Attachment Uploaded"),
        ("attachment_deleted", "Attachment Deleted"),  # already existed
        # ── FIFO settlement ──────────────────────────────────────────────────
        ("fifo_settlement_applied", "FIFO Settlement Applied"),
        ("fifo_settlement_cancelled", "FIFO Settlement Cancelled"),
        # ── Admin overrides ──────────────────────────────────────────────────
        ("admin_override", "Admin Override"),
        ("other", "Other"),
    ]
    PROOF_CHOICES = [
        ("yes", "Yes"),
        ("no", "No"),
        ("not_required", "Not Required"),
    ]

    timestamp = models.DateTimeField(auto_now_add=True)
    user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
    )
    event_type = models.CharField(max_length=30, choices=EVENT_TYPE_CHOICES)
    module = models.CharField(max_length=30)
    record_reference = models.CharField(max_length=100, blank=True)
    action_taken = models.TextField()
    previous_value = models.TextField(blank=True)
    new_value = models.TextField(blank=True)
    proof_document = models.CharField(
        max_length=15, choices=PROOF_CHOICES, default="not_required"
    )
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-timestamp"]
        verbose_name = "Audit Log"
        verbose_name_plural = "Audit Logs"

    def __str__(self):
        return f"{self.timestamp} — {self.event_type} — {self.record_reference}"

    @classmethod
    def log_event(
        cls,
        user,
        event_type,
        module,
        record_reference,
        action_taken,
        previous_value="",
        new_value="",
        proof_document="not_required",
        ip_address=None,
    ):
        return cls.objects.create(
            user=user,
            event_type=event_type,
            module=module,
            record_reference=record_reference,
            action_taken=action_taken,
            previous_value=previous_value,
            new_value=new_value,
            proof_document=proof_document,
            ip_address=ip_address,
        )
