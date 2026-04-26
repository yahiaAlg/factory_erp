"""
Inventory signals:
  - Cache old status for transition detection.
  - Apply stock change + create StockMovement when a StockAdjustment is approved
    or auto-validated.
"""

from django.db import transaction
from django.db.models.signals import pre_save, post_save
from django.dispatch import receiver
from django.utils import timezone

from .models import StockAdjustment, StockMovement


# ── Status transition tracking ────────────────────────────────────────────────


@receiver(pre_save, sender=StockAdjustment)
def cache_adjustment_old_status(sender, instance, **kwargs):
    """Store the pre-save status so post_save can detect transitions."""
    if instance.pk:
        instance._old_status = (
            StockAdjustment.objects.filter(pk=instance.pk)
            .values_list("status", flat=True)
            .first()
        )
    else:
        instance._old_status = None


# ── Core logic ────────────────────────────────────────────────────────────────

APPROVED_STATUSES = {"approved", "auto_validated"}


@receiver(post_save, sender=StockAdjustment)
def apply_stock_adjustment(sender, instance, **kwargs):
    """
    When a StockAdjustment transitions INTO an approved/auto_validated status,
    apply the quantity delta to the target stock record and record a StockMovement.

    Spec §5.5 — stock does not change until approval.
    Spec §5.7 — every change must produce a movement log entry.
    Spec Rule 22 — movement attributed to the approving user.
    """
    old = getattr(instance, "_old_status", None)
    new = instance.status

    # Only act on the transition INTO an approved state, not on every save.
    if new not in APPROVED_STATUSES or old in APPROVED_STATUSES:
        return

    with transaction.atomic():
        delta = (
            instance.quantity
            if instance.adjustment_type == "increase"
            else -instance.quantity
        )

        if instance.target_type == "raw_material" and instance.raw_material_id:
            target = instance.raw_material
            target.current_stock = max(0, target.current_stock + delta)
            target.save(update_fields=["current_stock"])
            movement = StockMovement(
                raw_material=target,
                movement_type="adjustment",
                quantity=delta,
                reference_document=f"ADJ-{instance.pk}",
                balance_after=target.current_stock,
                notes=instance.reason,
                created_by=instance.approved_by,
            )

        elif (
            instance.target_type == "finished_product" and instance.finished_product_id
        ):
            target = instance.finished_product
            target.current_stock = max(0, target.current_stock + delta)
            target.save(update_fields=["current_stock"])
            movement = StockMovement(
                finished_product=target,
                movement_type="adjustment",
                quantity=delta,
                reference_document=f"ADJ-{instance.pk}",
                balance_after=target.current_stock,
                notes=instance.reason,
                created_by=instance.approved_by,
            )
        else:
            return

        movement.save()
