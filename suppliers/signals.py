"""
Suppliers signals:

  Delivery Notes
  ──────────────
  • validated  → increase RawMaterial stock + StockMovement per line   (spec §4.2 Step 6)
  • cancelled  → reverse stock if it was previously validated            (spec §4.6)

  Payments — Mode 1 (per-invoice)
  ────────────────────────────────
  • SupplierPayment draft→applied → recalculate invoice balance          (spec §3.6)
  • SupplierPayment draft→applied → generate PurchaseReceipt PR-YYYY-NNNN (spec §19.3.1 Scenario A)
  • SupplierPayment applied→cancelled → void the linked receipt           (spec §19.9)

  Payments — Mode 2 (FIFO settlement)
  ─────────────────────────────────────
  • SupplierAccountPayment draft→applied
        → recalculate balance on every touched invoice                   (spec §16 / Rule 29)
        → generate one consolidated PurchaseReceipt                      (spec §19.3.1 Scenario B)
  • SupplierAccountPayment applied→cancelled → void the receipt          (spec §19.9)
"""

from django.db import transaction
from django.db.models.signals import pre_save, post_save
from django.dispatch import receiver
from django.utils import timezone

from inventory.models import RawMaterial, StockMovement
from .models import (
    SupplierDeliveryNote,
    SupplierPayment,
    SupplierAccountPayment,
    PurchaseReceipt,
)
from core.signal_utils import next_receipt_number


# ── Status transition caching ─────────────────────────────────────────────────


def _cache_old_status(instance, sender):
    if instance.pk:
        instance._old_status = (
            sender.objects.filter(pk=instance.pk)
            .values_list("status", flat=True)
            .first()
        )
    else:
        instance._old_status = None


@receiver(pre_save, sender=SupplierDeliveryNote)
def cache_delivery_note_status(sender, instance, **kwargs):
    _cache_old_status(instance, sender)


@receiver(pre_save, sender=SupplierPayment)
def cache_supplier_payment_status(sender, instance, **kwargs):
    _cache_old_status(instance, sender)


@receiver(pre_save, sender=SupplierAccountPayment)
def cache_account_payment_status(sender, instance, **kwargs):
    _cache_old_status(instance, sender)


# ── Delivery Note → stock ─────────────────────────────────────────────────────


@receiver(post_save, sender=SupplierDeliveryNote)
def handle_delivery_note_stock(sender, instance, **kwargs):
    """
    validated  : increase each raw material's current_stock + StockMovement
    cancelled  : if previously validated, reverse those increases
    """
    old = getattr(instance, "_old_status", None)
    new = instance.status

    if old == new:
        return

    if new == "validated" and old == "draft":
        _apply_delivery_note_stock(instance, direction=1)

    elif new == "cancelled" and old == "validated":
        _apply_delivery_note_stock(instance, direction=-1)


def _apply_delivery_note_stock(note, direction: int):
    """direction: +1 = add to stock (validation), -1 = remove (cancellation reversal)."""
    with transaction.atomic():
        for line in note.lines.select_related("raw_material"):
            material = line.raw_material
            delta = line.quantity_received * direction
            material.current_stock += delta
            material.save(update_fields=["current_stock"])
            StockMovement.objects.create(
                raw_material=material,
                movement_type="delivery_receipt" if direction == 1 else "adjustment",
                quantity=delta,
                reference_document=note.note_number,
                balance_after=material.current_stock,
                notes=f"{'Validated' if direction == 1 else 'Cancelled (reversed)'}: {note.note_number}",
                created_by=note.validated_by if direction == 1 else note.cancelled_by,
            )


# ── Mode 1: SupplierPayment ───────────────────────────────────────────────────


@receiver(post_save, sender=SupplierPayment)
def handle_supplier_payment_applied(sender, instance, **kwargs):
    """
    FIX: original only fired on created=True.
    Payments start as 'draft' and are applied later (an update, not a create).
    We must also handle the draft→applied transition on update.
    """
    old = getattr(instance, "_old_status", None)
    new = instance.status

    if old == new:
        return

    if new == "applied" and old != "applied":
        with transaction.atomic():
            # Recalculate the invoice balance first
            instance.invoice.recalculate_balance()
            # Generate receipt — only if none already exists
            if not PurchaseReceipt.objects.filter(supplier_payment=instance).exists():
                year = timezone.now().year
                receipt_number = next_receipt_number("PR", year, PurchaseReceipt)
                PurchaseReceipt.objects.create(
                    receipt_number=receipt_number,
                    receipt_date=instance.payment_date,
                    supplier=instance.invoice.supplier,
                    supplier_payment=instance,
                    total_amount_paid=instance.amount_paid,
                    payment_method=instance.payment_method,
                    bank_reference=instance.reference,
                    notes=instance.notes,
                )

    elif new == "cancelled" and old == "applied":
        # Void the linked receipt and restore the invoice balance
        PurchaseReceipt.objects.filter(supplier_payment=instance).update(
            status="voided"
        )
        instance.invoice.recalculate_balance()


# ── Mode 2: SupplierAccountPayment (FIFO) ─────────────────────────────────────


@receiver(post_save, sender=SupplierAccountPayment)
def handle_account_payment_applied(sender, instance, **kwargs):
    """
    FIX: receipt generation for FIFO settlement was completely absent.

    draft→applied:
      1. Recalculate balance on every invoice that received an allocation.
      2. Generate one consolidated PurchaseReceipt covering all touched invoices.
         (spec §19.3.1 Scenario B — "one consolidated receipt for the entire settlement")

    applied→cancelled:
      Void the receipt and restore all touched invoice balances.
    """
    old = getattr(instance, "_old_status", None)
    new = instance.status

    if old == new:
        return

    if new == "applied" and old != "applied":
        with transaction.atomic():
            # Recalculate every invoice this settlement touched
            touched_invoices = list(
                instance.allocations.select_related("invoice")
                .values_list("invoice", flat=True)
                .distinct()
            )
            from .models import SupplierInvoice

            for inv in SupplierInvoice.objects.filter(pk__in=touched_invoices):
                inv.recalculate_balance()

            # Stamp applied_at
            SupplierAccountPayment.objects.filter(pk=instance.pk).update(
                applied_at=timezone.now()
            )

            # Generate one consolidated receipt if none exists
            if not PurchaseReceipt.objects.filter(account_payment=instance).exists():
                year = timezone.now().year
                receipt_number = next_receipt_number("PR", year, PurchaseReceipt)
                PurchaseReceipt.objects.create(
                    receipt_number=receipt_number,
                    receipt_date=instance.payment_date,
                    supplier=instance.supplier,
                    account_payment=instance,
                    total_amount_paid=instance.total_amount,
                    payment_method=instance.payment_method,
                    bank_reference=instance.bank_reference,
                    notes=instance.notes,
                )

    elif new == "cancelled" and old == "applied":
        with transaction.atomic():
            PurchaseReceipt.objects.filter(account_payment=instance).update(
                status="voided"
            )
            touched_invoices = list(
                instance.allocations.values_list("invoice", flat=True).distinct()
            )
            from .models import SupplierInvoice

            for inv in SupplierInvoice.objects.filter(pk__in=touched_invoices):
                inv.recalculate_balance()
