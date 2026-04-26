"""
expenses/utils.py

Helpers for the expenses module:
  - resolve_initial_status: Rule 20 — route new expense to 'draft' or
    directly to 'validated' based on the approval threshold.
  - proof_document_required: Rule 26 — boolean check (used by views to
    decide whether to flag a missing-proof audit event).
"""

from __future__ import annotations

from decimal import Decimal


def resolve_initial_status(amount: Decimal) -> str:
    """
    Rule 20 — Return the correct initial status for a new expense.

    Below or equal to the approval threshold → 'validated' immediately.
    Above the threshold → 'draft', awaiting Administrator / Manager approval.
    """
    from core.models import Settings

    threshold = Settings.load().expense_approval_threshold
    return "draft" if amount > threshold else "validated"


def proof_document_required(amount: Decimal) -> bool:
    """
    Rule 26 — Return True when a proof document is mandatory
    (i.e. the expense is above the approval threshold).
    """
    from core.models import Settings

    return amount > Settings.load().expense_approval_threshold
