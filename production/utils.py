"""
production/utils.py

Business logic for the production module:
  - scale_formula_requirements: §6.3.2 material requirements calculation
  - check_production_deviations: Rule 25 tolerance checks
  - generate_production_order_number: thread-safe PO numbering
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import List, Optional

from django.utils import timezone


# ── Material requirements (spec §6.3.2) ───────────────────────────────────────


@dataclass
class MaterialRequirement:
    ingredient_id: int
    raw_material_id: int
    raw_material_name: str
    raw_material_code: str
    unit_of_measure: str
    planned_quantity: Decimal  # scaled to the production order quantity
    available_stock: Decimal
    sufficient: bool
    shortfall: Decimal  # 0 when sufficient


def scale_formula_requirements(
    formula, planned_quantity: Decimal
) -> List[MaterialRequirement]:
    """
    Scale formula ingredient quantities to *planned_quantity* output units.
    Returns a list of MaterialRequirement — one per formula ingredient.

    Used by:
      - The production order creation view (availability table, spec §6.3.2)
      - ProductionOrderConfirmForm.clean() (Rule 2)
      - ProductionOrderIngredient pre-population when a PO is confirmed
    """
    if not formula.output_quantity or formula.output_quantity == 0:
        return []

    scale = planned_quantity / formula.output_quantity
    requirements = []

    for ing in formula.ingredients.select_related("raw_material"):
        ing.raw_material.refresh_from_db(fields=["current_stock"])
        scaled_qty = ing.quantity_required * scale
        available = ing.raw_material.current_stock
        sufficient = available >= scaled_qty
        requirements.append(
            MaterialRequirement(
                ingredient_id=ing.pk,
                raw_material_id=ing.raw_material.pk,
                raw_material_name=ing.raw_material.name,
                raw_material_code=ing.raw_material.code,
                unit_of_measure=ing.unit_of_measure,
                planned_quantity=scaled_qty,
                available_stock=available,
                sufficient=sufficient,
                shortfall=max(Decimal("0"), scaled_qty - available),
            )
        )

    return requirements


# ── Deviation detection (Rule 25) ─────────────────────────────────────────────


@dataclass
class DeviationWarning:
    kind: str  # "overconsumption" | "underyield" | "excess_rejects"
    ingredient_name: Optional[str]  # None for yield/reject warnings
    actual_pct: Decimal  # deviation as a percentage (always positive)
    tolerance_pct: Decimal
    description: str


def check_production_deviations(
    order, actual_ingredients, settings=None
) -> List[DeviationWarning]:
    """
    Compare a production order's actuals against planned figures and
    configured tolerances (from Settings singleton).

    Returns a (possibly empty) list of DeviationWarning.  The caller
    (form or view) decides whether to block completion or just warn.

    Args:
        order:               ProductionOrder instance (must have planned_quantity set)
        actual_ingredients:  Iterable of ProductionOrderIngredient instances
        settings:            Settings instance (loads from DB if None)
    """
    from core.models import Settings as _Settings

    if settings is None:
        settings = _Settings.load()

    warnings: List[DeviationWarning] = []
    planned_qty = order.planned_quantity or Decimal("1")

    overconsumption_tol = settings.production_overconsumption_tolerance_percent
    underyield_tol = settings.production_underyield_tolerance_percent
    reject_tol = settings.production_reject_tolerance_percent

    # ── Over-consumption per ingredient ──────────────────────────────────────
    for ing in actual_ingredients:
        if not ing.planned_quantity or ing.planned_quantity == 0:
            continue
        over_pct = (
            (ing.actual_quantity - ing.planned_quantity) / ing.planned_quantity * 100
        )
        if over_pct > overconsumption_tol:
            warnings.append(
                DeviationWarning(
                    kind="overconsumption",
                    ingredient_name=ing.raw_material.name,
                    actual_pct=over_pct.quantize(Decimal("0.1")),
                    tolerance_pct=overconsumption_tol,
                    description=(
                        f"{ing.raw_material.name}: consumed {ing.actual_quantity} "
                        f"vs planned {ing.planned_quantity} "
                        f"({over_pct:.1f}% over, tolerance {overconsumption_tol}%)."
                    ),
                )
            )

    # ── Under-yield ──────────────────────────────────────────────────────────
    actual_good = order.actual_quantity_produced or Decimal("0")
    yield_shortfall_pct = (planned_qty - actual_good) / planned_qty * 100
    if yield_shortfall_pct > underyield_tol:
        warnings.append(
            DeviationWarning(
                kind="underyield",
                ingredient_name=None,
                actual_pct=yield_shortfall_pct.quantize(Decimal("0.1")),
                tolerance_pct=underyield_tol,
                description=(
                    f"Output under-yield: produced {actual_good} good units "
                    f"vs {planned_qty} planned "
                    f"({yield_shortfall_pct:.1f}% below, tolerance {underyield_tol}%)."
                ),
            )
        )

    # ── Excess rejects ────────────────────────────────────────────────────────
    rejected = order.rejected_quantity or Decimal("0")
    reject_pct = rejected / planned_qty * 100
    if reject_pct > reject_tol:
        warnings.append(
            DeviationWarning(
                kind="excess_rejects",
                ingredient_name=None,
                actual_pct=reject_pct.quantize(Decimal("0.1")),
                tolerance_pct=reject_tol,
                description=(
                    f"Reject rate {reject_pct:.1f}% exceeds tolerance {reject_tol}%: "
                    f"{rejected} rejected out of {planned_qty} planned."
                ),
            )
        )

    return warnings


# ── Order number generation ───────────────────────────────────────────────────


def generate_production_order_number() -> str:
    """
    Thread-safe sequential production order number.
    Format: PO-<YEAR>-<NNNN>   e.g. PO-2026-0042

    Must be called inside a ``transaction.atomic()`` block.
    """
    from core.utils import next_document_number
    from .models import ProductionOrder

    year = timezone.now().year
    return next_document_number("PO", year, ProductionOrder, field="order_number")
