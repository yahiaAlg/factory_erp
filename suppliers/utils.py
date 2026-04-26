"""
suppliers/utils.py

FIFO payment allocation engine (spec §16, Rules 28-30).

The core function ``compute_fifo_allocation`` is used in two places:
  1. The settlement *form* preview — to show the Accountant how the money
     will be distributed before they confirm.
  2. The *view* that applies the settlement — to actually create the
     SupplierAccountPaymentAllocation records.

Keeping the logic here (not in forms or views) means both callers stay thin
and the FIFO ordering is guaranteed to be identical in both contexts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import List

from django.db import transaction


@dataclass
class FifoLinePreview:
    """One line in the allocation preview table (spec §16.4 Step 3)."""

    invoice_id: int
    invoice_number: str
    invoice_date: object  # datetime.date
    balance_due: Decimal
    amount_applied: Decimal
    remaining_balance: Decimal
    fully_cleared: bool


@dataclass
class FifoAllocationResult:
    """Full result returned by compute_fifo_allocation."""

    lines: List[FifoLinePreview] = field(default_factory=list)
    total_applied: Decimal = Decimal("0")
    total_remaining_debt: Decimal = Decimal("0")
    # True when the payment exactly clears all outstanding invoices
    clears_all: bool = False


def compute_fifo_allocation(supplier, payment_amount: Decimal) -> FifoAllocationResult:
    """
    Rule 29 — Distribute *payment_amount* across the supplier's unpaid
    invoices in ascending invoice_date order (oldest first). Ties broken
    by ascending invoice pk (lower number first).

    Returns a FifoAllocationResult describing how the money would be spread.
    Does NOT write anything to the database — safe to call from a form preview.

    Args:
        supplier:        A Supplier model instance.
        payment_amount:  The gross amount the Accountant intends to pay.
    """
    from .models import SupplierInvoice  # local import avoids circular

    outstanding_invoices = SupplierInvoice.objects.filter(
        supplier=supplier, status__in=["issued", "partially_paid"]
    ).order_by(
        "invoice_date", "pk"
    )  # Rule 29 — oldest first, then by pk

    remaining = payment_amount
    lines: List[FifoLinePreview] = []

    for inv in outstanding_invoices:
        if remaining <= Decimal("0"):
            break
        applied = min(remaining, inv.balance_due)
        new_balance = inv.balance_due - applied
        remaining -= applied
        lines.append(
            FifoLinePreview(
                invoice_id=inv.pk,
                invoice_number=inv.invoice_number,
                invoice_date=inv.invoice_date,
                balance_due=inv.balance_due,
                amount_applied=applied,
                remaining_balance=new_balance,
                fully_cleared=(new_balance <= Decimal("0")),
            )
        )

    total_debt = sum(inv.balance_due for inv in outstanding_invoices)

    return FifoAllocationResult(
        lines=lines,
        total_applied=payment_amount - remaining,
        total_remaining_debt=total_debt - (payment_amount - remaining),
        clears_all=(remaining >= Decimal("0") and total_debt <= payment_amount),
    )


def apply_fifo_allocation(account_payment) -> List:
    """
    Persist the FIFO allocation:
      - Create one SupplierAccountPaymentAllocation per touched invoice.
      - Recalculate each invoice balance (done by the signal, but also
        available here for programmatic/admin use).

    Must be called inside a ``transaction.atomic()`` block.
    Returns the list of created allocation objects.
    """
    from .models import SupplierAccountPaymentAllocation, SupplierInvoice

    result = compute_fifo_allocation(
        account_payment.supplier, account_payment.total_amount
    )
    allocations = []

    for line in result.lines:
        alloc = SupplierAccountPaymentAllocation.objects.create(
            account_payment=account_payment,
            invoice_id=line.invoice_id,
            amount_applied=line.amount_applied,
        )
        allocations.append(alloc)
        # Recalculate the touched invoice immediately so its status is correct
        # (the signal also does this, but being explicit here prevents gaps).
        SupplierInvoice.objects.get(pk=line.invoice_id).recalculate_balance()

    return allocations


def supplier_outstanding_invoices(supplier):
    """
    Return a queryset of the supplier's unpaid invoices in FIFO order.
    Used by the settlement view to build the preview table.
    """
    from .models import SupplierInvoice

    return SupplierInvoice.objects.filter(
        supplier=supplier, status__in=["issued", "partially_paid"]
    ).order_by("invoice_date", "pk")
