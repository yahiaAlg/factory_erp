"""
audit_logs/utils.py

Request-aware wrapper around AuditLog.log_event.
Every view that performs a sensitive operation calls log() from here so that
IP address and user are captured automatically from the request object.
"""

from __future__ import annotations

from core.utils import get_client_ip
from .models import AuditLog


def log(
    request,
    event_type: str,
    module: str,
    record_reference: str,
    action_taken: str,
    previous_value: str = "",
    new_value: str = "",
    proof_document: str = "not_required",
) -> AuditLog:
    """
    Create an AuditLog entry, pulling user and IP from *request*.

    Args:
        request:          Django HttpRequest (may be None for programmatic calls)
        event_type:       One of AuditLog.EVENT_TYPE_CHOICES keys
        module:           Short module name, e.g. "suppliers", "inventory"
        record_reference: Document number or pk string, e.g. "SDN-2026-0003"
        action_taken:     Human-readable description of what happened
        previous_value:   State/value before the change (optional)
        new_value:        State/value after the change (optional)
        proof_document:   "yes" | "no" | "not_required"
    """
    user = getattr(request, "user", None)
    ip = get_client_ip(request) if request else None

    return AuditLog.log_event(
        user=user if (user and user.is_authenticated) else None,
        event_type=event_type,
        module=module,
        record_reference=record_reference,
        action_taken=action_taken,
        previous_value=previous_value,
        new_value=new_value,
        proof_document=proof_document,
        ip_address=ip,
    )


# ── Convenience aliases keyed by event_type ───────────────────────────────────
# These thin wrappers keep call-sites readable and consistent.


def log_created(request, module, ref, description, proof="not_required"):
    return log(request, "created", module, ref, description, proof_document=proof)


def log_validated(request, module, ref, description, proof="not_required"):
    return log(request, "validated", module, ref, description, proof_document=proof)


def log_confirmed(request, module, ref, description):
    return log(request, "confirmed", module, ref, description)


def log_dispatched(request, module, ref, description):
    return log(request, "dispatched", module, ref, description)


def log_cancelled(request, module, ref, previous_status):
    return log(
        request,
        "cancelled",
        module,
        ref,
        f"Document cancelled.",
        previous_value=previous_status,
        new_value="cancelled",
    )


def log_stock_adjustment_created(request, ref, description, proof_present: bool):
    return log(
        request,
        "stock_adjustment_created",
        "inventory",
        ref,
        description,
        proof_document="yes" if proof_present else "no",
    )


def log_stock_adjustment_approved(request, ref, description):
    return log(request, "stock_adjustment_approved", "inventory", ref, description)


def log_stock_adjustment_rejected(request, ref, reason):
    return log(
        request,
        "stock_adjustment_rejected",
        "inventory",
        ref,
        f"Stock adjustment rejected. Reason: {reason}",
    )


def log_expense_approved(request, ref, amount):
    return log(
        request, "expense_approved", "expenses", ref, f"Expense approved: {amount}"
    )


def log_expense_rejected(request, ref, reason):
    return log(
        request,
        "expense_rejected",
        "expenses",
        ref,
        f"Expense rejected. Reason: {reason}",
    )


def log_payment(request, module, ref, amount, method):
    return log(
        request,
        "paid",
        module,
        ref,
        f"Payment of {amount} recorded via {method}.",
    )


def log_fifo_settlement(request, ref, supplier_name, total, invoices_touched: list):
    invoice_list = ", ".join(str(i) for i in invoices_touched)
    return log(
        request,
        "fifo_settlement_applied",
        "suppliers",
        ref,
        f"FIFO settlement of {total} applied to supplier '{supplier_name}'. "
        f"Invoices touched: {invoice_list}.",
    )


def log_attachment_uploaded(request, module, ref, filename):
    return log(
        request,
        "attachment_uploaded",
        module,
        ref,
        f"Proof document attached: {filename}.",
        proof_document="yes",
    )


def log_attachment_deleted(request, module, ref, filename):
    return log(
        request,
        "attachment_deleted",
        module,
        ref,
        f"Proof document deleted by Administrator: {filename}.",
    )


def log_partial_completion(request, order_number, qty_good, qty_rejected):
    return log(
        request,
        "partial_completion",
        "production",
        order_number,
        f"Partial completion recorded: {qty_good} good units, "
        f"{qty_rejected} rejected.",
    )


def log_role_changed(request, target_username, old_role, new_role):
    return log(
        request,
        "role_changed",
        "core",
        target_username,
        f"User role changed from '{old_role}' to '{new_role}'.",
        previous_value=old_role,
        new_value=new_role,
    )
