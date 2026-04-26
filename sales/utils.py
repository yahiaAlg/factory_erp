"""
sales/utils.py

Business logic for the sales module:
  - prefill_invoice_from_delivery_note: spec §10.3 pre-fill logic
  - check_credit_limit: spec §8.4 credit-limit warning
  - assert_stock_for_dispatch: Rule 1 atomic stock check before dispatch
  - generate_delivery_note_number / generate_invoice_number: sequential numbering
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

from django.db import transaction
from django.utils import timezone


# ── Invoice pre-fill (spec §10.3) ─────────────────────────────────────────────


def prefill_invoice_from_delivery_note(
    delivery_note, tax_rate: Optional[Decimal] = None
) -> dict:
    """
    Build a dict of initial values for ClientInvoiceForm and its line formset,
    derived from a dispatched/delivered ClientDeliveryNote.

    Args:
        delivery_note:  ClientDeliveryNote instance (must be dispatched/delivered)
        tax_rate:       Override tax rate; if None, uses Settings.default_tax_rate

    Returns dict with keys:
        invoice_initial   - kwargs for ClientInvoiceForm initial
        line_initials     - list of dicts for ClientInvoiceLineFormSet initial
    """
    from core.models import Settings
    from datetime import timedelta

    settings = Settings.load()
    effective_tax_rate = tax_rate if tax_rate is not None else settings.default_tax_rate

    client = delivery_note.client
    invoice_date = timezone.now().date()
    due_date = invoice_date + timedelta(days=client.payment_terms_days)

    line_initials = []
    subtotal = Decimal("0")

    for line in delivery_note.lines.select_related("product").all():
        remaining = line.remaining_to_invoice()
        if remaining <= 0:
            continue
        line_total = remaining * line.unit_price - line.discount_amount
        subtotal += line_total
        line_initials.append(
            {
                "product": line.product,
                "description": line.description or line.product.name,
                "quantity": remaining,
                "unit_of_measure": line.unit_of_measure,
                "unit_price": line.unit_price,
                "discount_amount": line.discount_amount,
            }
        )

    tax_amount = (subtotal * effective_tax_rate / 100).quantize(Decimal("0.01"))
    total = subtotal + tax_amount

    invoice_initial = {
        "client": client,
        "invoice_date": invoice_date,
        "due_date": due_date,
        "delivery_notes": [delivery_note],
        "tax_rate": effective_tax_rate,
        "subtotal": subtotal,
        "tax_amount": tax_amount,
        "total_amount_due": total,
        "payment_instructions": settings.operating_currency,
    }

    return {"invoice_initial": invoice_initial, "line_initials": line_initials}


# ── Credit limit check (spec §8.4) ───────────────────────────────────────────


def check_credit_limit(client, new_delivery_value: Decimal) -> dict:
    """
    Check whether adding *new_delivery_value* to the client's outstanding
    balance would exceed their credit limit.

    Returns a dict:
        exceeded      - bool
        outstanding   - current outstanding unpaid invoice total
        credit_limit  - the configured limit (None if no limit)
        would_be      - outstanding + new_delivery_value
    """
    from clients.models import Client
    from django.db.models import Sum
    from sales.models import ClientInvoice

    outstanding = ClientInvoice.objects.filter(
        client=client, status__in=["issued", "partially_paid"]
    ).aggregate(total=Sum("balance_due"))["total"] or Decimal("0")
    would_be = outstanding + new_delivery_value
    limit = client.credit_limit

    return {
        "exceeded": (limit is not None and would_be > limit),
        "outstanding": outstanding,
        "credit_limit": limit,
        "would_be": would_be,
    }


# ── Atomic stock guard for dispatch (Rule 1) ──────────────────────────────────


def assert_stock_for_dispatch(delivery_note) -> list[str]:
    """
    Re-check that every line on the delivery note can still be fulfilled from
    current stock at the moment of dispatch (race-condition-safe).

    Call this inside a ``transaction.atomic()`` with ``select_for_update`` on
    the relevant FinishedProduct rows before changing DN status to 'dispatched'.

    Returns a (possibly empty) list of human-readable error strings.
    If the list is non-empty, the view must abort the dispatch.
    """
    from inventory.models import FinishedProduct

    errors = []
    product_ids = list(
        delivery_note.lines.values_list("product_id", flat=True).distinct()
    )
    # Lock product rows for the duration of the transaction
    products = {
        p.pk: p
        for p in FinishedProduct.objects.select_for_update().filter(pk__in=product_ids)
    }

    for line in delivery_note.lines.select_related("product"):
        product = products.get(line.product_id)
        if product and line.quantity > product.current_stock:
            errors.append(
                f"{product.name}: requested {line.quantity} "
                f"{line.unit_of_measure}, available {product.current_stock}."
            )
    return errors


# ── Document numbering ────────────────────────────────────────────────────────


def generate_delivery_note_number() -> str:
    """Thread-safe CDN-YYYY-NNNN generator. Call inside transaction.atomic()."""
    from core.utils import next_document_number
    from .models import ClientDeliveryNote

    return next_document_number(
        "CDN", timezone.now().year, ClientDeliveryNote, field="note_number"
    )


def generate_invoice_number() -> str:
    """Thread-safe INV-YYYY-NNNN generator. Call inside transaction.atomic()."""
    from core.utils import next_document_number
    from .models import ClientInvoice

    return next_document_number(
        "INV", timezone.now().year, ClientInvoice, field="invoice_number"
    )
