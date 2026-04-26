"""
inventory/utils.py

Reusable helpers for stock operations:
  - record_stock_movement: single authoritative function for writing a
    StockMovement and updating the target's current_stock atomically.
  - check_raw_material_availability: used by production utils and views.
  - low_stock_items: dashboard / alert helpers.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

from django.contrib.auth.models import User
from django.db import transaction

from .models import RawMaterial, FinishedProduct, StockMovement


def record_stock_movement(
    *,
    raw_material: Optional[RawMaterial] = None,
    finished_product: Optional[FinishedProduct] = None,
    movement_type: str,
    quantity: Decimal,  # positive = inbound, negative = outbound
    reference_document: str,
    notes: str = "",
    created_by: Optional[User] = None,
) -> StockMovement:
    """
    Apply *quantity* delta to the target item's current_stock and create a
    StockMovement record — all inside the caller's transaction.

    This is the single authoritative path for all stock changes outside of
    signals (which call it indirectly). Views should NOT call save() on
    current_stock directly; they should call this function instead.

    Raises:
        ValueError: if neither or both target arguments are supplied.
    """
    if (raw_material is None) == (finished_product is None):
        raise ValueError(
            "Exactly one of raw_material or finished_product must be provided."
        )

    target = raw_material or finished_product
    target.refresh_from_db(fields=["current_stock"])
    new_stock = target.current_stock + quantity

    # Prevent negative stock (Rule 1 / spec §5.4).
    # For outbound movements that would push stock negative, clamp to 0 and
    # let the caller decide whether to raise an error.
    if new_stock < 0:
        new_stock = Decimal("0")

    target.current_stock = new_stock
    target.save(update_fields=["current_stock"])

    kwargs = dict(
        movement_type=movement_type,
        quantity=quantity,
        reference_document=reference_document,
        balance_after=new_stock,
        notes=notes,
        created_by=created_by,
    )
    if raw_material:
        kwargs["raw_material"] = raw_material
    else:
        kwargs["finished_product"] = finished_product

    return StockMovement.objects.create(**kwargs)


# ── Availability checks ───────────────────────────────────────────────────────


def check_raw_material_availability(
    requirements: list[tuple[RawMaterial, Decimal]],
) -> list[dict]:
    """
    Given a list of (RawMaterial, required_quantity) pairs, return a list of
    dicts describing each material's status.  Used by production views to build
    the material availability table (spec §6.3.2).

    Each dict contains:
        material      - RawMaterial instance
        required      - Decimal required quantity
        available     - Decimal current stock
        sufficient    - bool
        shortfall     - Decimal (0 if sufficient)
    """
    results = []
    for material, required in requirements:
        material.refresh_from_db(fields=["current_stock"])
        available = material.current_stock
        sufficient = available >= required
        results.append(
            {
                "material": material,
                "required": required,
                "available": available,
                "sufficient": sufficient,
                "shortfall": max(Decimal("0"), required - available),
            }
        )
    return results


# ── Low-stock helpers (spec §5.6, §7.6, §12.2) ───────────────────────────────


def low_stock_raw_materials():
    """Return RawMaterial qs where current_stock ≤ minimum_stock_level."""
    from django.db.models import F

    return RawMaterial.objects.filter(
        status="active", current_stock__lte=F("minimum_stock_level")
    ).order_by("name")


def low_stock_finished_products():
    """Return FinishedProduct qs where current_stock ≤ minimum_stock_level."""
    from django.db.models import F

    return FinishedProduct.objects.filter(
        status="active", current_stock__lte=F("minimum_stock_level")
    ).order_by("name")
