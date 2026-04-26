"""
Shared utilities for signals across the ERP.
"""

from django.db import transaction
from django.db.models import Max


def next_receipt_number(prefix: str, year: int, model_class) -> str:
    """
    Thread-safe sequential receipt number generator.
    Format: <PREFIX>-<YEAR>-<NNNN>  e.g. PR-2026-0042

    Uses select_for_update on the aggregate row to serialise concurrent requests
    within a transaction. The caller must already be inside transaction.atomic().
    """
    pattern = f"{prefix}-{year}-"
    # Lock all matching rows so a concurrent call waits rather than picking the same number.
    last_num = 0
    last = (
        model_class.objects.select_for_update()
        .filter(receipt_number__startswith=pattern)
        .aggregate(max_num=Max("receipt_number"))["max_num"]
    )
    if last:
        try:
            last_num = int(last.split("-")[-1])
        except (ValueError, AttributeError):
            last_num = 0
    return f"{prefix}-{year}-{last_num + 1:04d}"
