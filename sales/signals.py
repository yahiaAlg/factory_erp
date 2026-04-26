"""
Sales signals:

  ClientPayment
  ─────────────
  • draft → applied : recalculate invoice balance + auto-generate SalesReceipt (spec §10.6 / §19.4)
  • applied → cancelled : void the linked receipt + restore invoice balance

FIX 1: original only fired on created=True.
        Payments start as 'draft' and are applied later (an UPDATE, not an INSERT).
        Added pre_save caching + transition detection — mirrors the SupplierPayment fix.

FIX 2: receipt number generation had a race condition (no lock, no transaction).
        Now uses next_receipt_number() from core.signal_utils inside transaction.atomic().

FIX 3: invoice balance was never recalculated and receipt was never voided on cancellation.
"""

from django.db import transaction
from django.db.models.signals import pre_save, post_save
from django.dispatch import receiver
from django.utils import timezone

from core.signal_utils import next_receipt_number
from .models import ClientPayment, ClientInvoice, SalesReceipt


# ── Status transition caching ─────────────────────────────────────────────────


@receiver(pre_save, sender=ClientPayment)
def cache_client_payment_status(sender, instance, **kwargs):
    """Store the pre-save status so post_save can detect transitions."""
    if instance.pk:
        instance._old_status = (
            ClientPayment.objects.filter(pk=instance.pk)
            .values_list("status", flat=True)
            .first()
        )
    else:
        instance._old_status = None


# ── Core logic ────────────────────────────────────────────────────────────────


@receiver(post_save, sender=ClientPayment)
def handle_client_payment(sender, instance, **kwargs):
    """
    draft → applied : recalculate invoice balance + generate SalesReceipt.
    applied → cancelled : void the receipt + restore invoice balance.
    """
    old = getattr(instance, "_old_status", None)
    new = instance.status

    if old == new:
        return

    if new == "applied" and old != "applied":
        with transaction.atomic():
            # Update invoice balance and status first
            instance.invoice.recalculate_balance()

            # Generate receipt — idempotent guard prevents duplicates
            if not SalesReceipt.objects.filter(client_payment=instance).exists():
                year = timezone.now().year
                receipt_number = next_receipt_number("SR", year, SalesReceipt)
                SalesReceipt.objects.create(
                    receipt_number=receipt_number,
                    receipt_date=instance.payment_date,
                    client=instance.invoice.client,
                    client_payment=instance,
                    total_amount_received=instance.amount_paid,
                    payment_method=instance.payment_method,
                    payment_reference=instance.reference,
                    notes=instance.notes,
                )

    elif new == "cancelled" and old == "applied":
        with transaction.atomic():
            # Void the receipt; do not delete — spec §19.9
            SalesReceipt.objects.filter(client_payment=instance).update(status="voided")
            # Restore invoice balance
            instance.invoice.recalculate_balance()
