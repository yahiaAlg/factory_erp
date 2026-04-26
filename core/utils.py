"""
core/utils.py

General-purpose helpers used across every module:
  - IP extraction from requests (for audit logs)
  - Role-based permission guard (decorator + callable)
  - Sequential document-number generator (not receipt numbers — those live
    in core/signal_utils.py used by signals)
"""

from __future__ import annotations

import functools
from typing import Iterable

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Max


# ── Network ───────────────────────────────────────────────────────────────────


def get_client_ip(request) -> str | None:
    """
    Return the real client IP, honouring X-Forwarded-For if set by a trusted
    proxy (common in production behind Nginx/Gunicorn).
    """
    forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


# ── Permission helpers ────────────────────────────────────────────────────────


def user_has_role(user, *roles: str) -> bool:
    """
    Return True if the authenticated user's profile role is in *roles*.
    Superusers always pass.
    """
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    try:
        return user.profile.role in roles
    except AttributeError:
        return False


def require_role(*roles: str):
    """
    View decorator — raises PermissionDenied (→ HTTP 403) if the logged-in
    user's role is not in *roles*.

    Usage::

        @require_role("administrator", "storekeeper")
        def validate_delivery_note(request, pk): ...
    """

    def decorator(view_func):
        @functools.wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not user_has_role(request.user, *roles):
                raise PermissionDenied(
                    f"This action requires one of the following roles: "
                    f"{', '.join(roles)}."
                )
            return view_func(request, *args, **kwargs)

        return wrapper

    return decorator


# ── Document number generator ─────────────────────────────────────────────────


def next_document_number(
    prefix: str, year: int, model_class, field: str = "order_number"
) -> str:
    """
    Thread-safe sequential document number generator for non-receipt documents.
    Format: <PREFIX>-<YEAR>-<NNNN>   e.g. PO-2026-0007

    Must be called inside a ``transaction.atomic()`` block.

    Args:
        prefix:      Short uppercase prefix (e.g. "PO", "SDN", "CDN")
        year:        4-digit year (typically timezone.now().year)
        model_class: The Django model whose *field* holds the document number
        field:       The CharField storing the sequence (default "order_number")
    """
    pattern = f"{prefix}-{year}-"
    agg_field = f"{field}__max"
    last = (
        model_class.objects.select_for_update()
        .filter(**{f"{field}__startswith": pattern})
        .aggregate(Max(field))[agg_field]
    )
    last_num = 0
    if last:
        try:
            last_num = int(last.split("-")[-1])
        except (ValueError, AttributeError):
            last_num = 0
    return f"{prefix}-{year}-{last_num + 1:04d}"
