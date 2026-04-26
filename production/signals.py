"""
Production signals:

  ProductionCompletionEntry (partial, spec §6.3.7)
  ─────────────────────────────────────────────────
  • post_save (created) → credit FP stock immediately for good units in the entry.
    Raw material consumption is deferred to full order completion so that the
    Production Manager can still adjust actual quantities before closing.

  ProductionOrder
  ───────────────
  • confirmed / in_progress → completed (spec §6.3.6)
        1. Reduce each raw material by its actual_quantity (ProductionOrderIngredient).
        2. Credit finished product stock for the REMAINING good output not yet credited
           by partial completion entries (avoids double-counting).

  • in_progress / confirmed → cancelled (spec §6.3.3 / §15)
        Reverse any FP stock already credited via partial completion entries.
        Raw materials have NOT been deducted before full completion, so no RM reversal.
"""

from django.db import transaction
from django.db.models import Sum
from django.db.models.signals import pre_save, post_save
from django.dispatch import receiver

from inventory.models import StockMovement
from .models import ProductionOrder, ProductionCompletionEntry


# ── Status transition caching ─────────────────────────────────────────────────


@receiver(pre_save, sender=ProductionOrder)
def cache_production_order_status(sender, instance, **kwargs):
    """Store the pre-save status so post_save can detect transitions."""
    if instance.pk:
        instance._old_status = (
            ProductionOrder.objects.filter(pk=instance.pk)
            .values_list("status", flat=True)
            .first()
        )
    else:
        instance._old_status = None


# ── ProductionOrder transitions ───────────────────────────────────────────────


@receiver(post_save, sender=ProductionOrder)
def handle_production_order_transition(sender, instance, **kwargs):
    old = getattr(instance, "_old_status", None)
    new = instance.status

    if old == new:
        return

    if new == "completed" and old in ("in_progress", "confirmed"):
        _complete_production_order(instance)

    elif new == "cancelled" and old in ("in_progress", "confirmed"):
        _cancel_production_order(instance)


def _complete_production_order(order):
    """
    Settle all stock movements for a completed production order.

    Raw materials: deduct actual_quantity for every ProductionOrderIngredient.
    Finished product: credit the portion NOT yet credited by partial entries.
    """
    with transaction.atomic():
        # ── 1. Raw material deductions ────────────────────────────────────────
        for ingredient in order.actual_ingredients.select_related("raw_material"):
            if not ingredient.actual_quantity:
                continue
            material = ingredient.raw_material
            # Re-fetch inside the transaction to avoid stale stock value
            material.refresh_from_db(fields=["current_stock"])
            material.current_stock = max(
                0, material.current_stock - ingredient.actual_quantity
            )
            material.save(update_fields=["current_stock"])
            StockMovement.objects.create(
                raw_material=material,
                movement_type="production_consumption",
                quantity=-ingredient.actual_quantity,
                reference_document=order.order_number,
                balance_after=material.current_stock,
                notes=f"Production order {order.order_number} — final completion",
                created_by=order.completed_by,
            )

        # ── 2. Finished product credit — only what partial entries haven't credited ──
        already_credited = (
            StockMovement.objects.filter(
                finished_product=order.product,
                movement_type="production_output",
                reference_document=order.order_number,
            ).aggregate(total=Sum("quantity"))["total"]
            or 0
        )
        remaining = order.actual_quantity_produced - already_credited
        if remaining > 0:
            product = order.product
            product.refresh_from_db(fields=["current_stock"])
            product.current_stock += remaining
            product.save(update_fields=["current_stock"])
            StockMovement.objects.create(
                finished_product=product,
                movement_type="production_output",
                quantity=remaining,
                reference_document=order.order_number,
                balance_after=product.current_stock,
                notes=f"Production order {order.order_number} — final output ({remaining} units)",
                created_by=order.completed_by,
            )


def _cancel_production_order(order):
    """
    Reverse any FP stock credited by partial completion entries.
    Raw material stock is untouched (deduction only happens at full completion).
    """
    with transaction.atomic():
        already_credited = (
            StockMovement.objects.filter(
                finished_product=order.product,
                movement_type="production_output",
                reference_document=order.order_number,
            ).aggregate(total=Sum("quantity"))["total"]
            or 0
        )
        if already_credited <= 0:
            return

        product = order.product
        product.refresh_from_db(fields=["current_stock"])
        product.current_stock = max(0, product.current_stock - already_credited)
        product.save(update_fields=["current_stock"])
        StockMovement.objects.create(
            finished_product=product,
            movement_type="adjustment",
            quantity=-already_credited,
            reference_document=order.order_number,
            balance_after=product.current_stock,
            notes=f"Production order {order.order_number} cancelled — reversing {already_credited} partially produced units",
            created_by=order.created_by,
        )


# ── Partial completion entries (spec §6.3.7) ──────────────────────────────────


@receiver(post_save, sender=ProductionCompletionEntry)
def handle_partial_completion(sender, instance, created, **kwargs):
    """
    Each new completion entry immediately credits FP stock for good units.
    Rejected units are excluded (spec Rule 18: rejects never enter sellable stock).
    Editing an existing entry is intentionally ignored — quantities are immutable
    once recorded; corrections go through the Administrator.
    """
    if not created:
        return

    good_qty = instance.quantity_produced - (instance.rejected_quantity or 0)
    if good_qty <= 0:
        return

    with transaction.atomic():
        product = instance.production_order.product
        product.refresh_from_db(fields=["current_stock"])
        product.current_stock += good_qty
        product.save(update_fields=["current_stock"])
        StockMovement.objects.create(
            finished_product=product,
            movement_type="production_output",
            quantity=good_qty,
            reference_document=instance.production_order.order_number,
            balance_after=product.current_stock,
            notes=(
                f"Partial completion entry #{instance.pk} for order "
                f"{instance.production_order.order_number} — {good_qty} good units"
            ),
            created_by=instance.recorded_by,
        )
