"""
suppliers/views.py

Supplier CRUD.
SupplierDeliveryNote: create/edit (draft) → validate → cancel.
SupplierInvoice: create → issue → cancel.
SupplierPayment (Mode 1): create → apply → cancel.
SupplierAccountPayment (Mode 2 FIFO): create → preview → apply → cancel.
DocumentAttachment: upload / delete proof docs.

Rules:
  Rule 5  — active supplier only (form)
  Rule 23 — high-value delivery requires proof doc (view enforces on validate)
  Rule 28 — FIFO settlement ≤ outstanding debt (form)
  Rule 29 — FIFO oldest-first allocation (utils)
"""

from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

import audit_logs.utils as alog
from core.models import DocumentAttachment, Settings
from core.utils import require_role
from inventory.utils import record_stock_movement
from .forms import (
    SupplierAccountPaymentForm,
    SupplierDeliveryNoteForm,
    SupplierDeliveryNoteLineFormSet,
    SupplierForm,
    SupplierInvoiceForm,
    SupplierPaymentForm,
)
from .models import (
    PurchaseReceipt,
    Supplier,
    SupplierAccountPayment,
    SupplierDeliveryNote,
    SupplierInvoice,
    SupplierPayment,
)
from .utils import (
    apply_fifo_allocation,
    compute_fifo_allocation,
    supplier_outstanding_invoices,
)


# ── Suppliers ─────────────────────────────────────────────────────────────────


@login_required
@require_role("administrator", "storekeeper", "accountant", "manager")
def supplier_list(request):
    qs = Supplier.objects.all()
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    if q:
        qs = qs.filter(name__icontains=q) | qs.filter(code__icontains=q)
    if status in ("active", "inactive"):
        qs = qs.filter(status=status)
    paginator = Paginator(qs.order_by("name"), 25)
    return render(
        request,
        "suppliers/supplier_list.html",
        {
            "page_obj": paginator.get_page(request.GET.get("page")),
            "filters": {"q": q, "status": status},
        },
    )


@login_required
@require_role("administrator", "storekeeper", "accountant", "manager")
def supplier_detail(request, pk):
    supplier = get_object_or_404(Supplier, pk=pk)
    notes = supplier.delivery_notes.order_by("-delivery_date")[:10]
    invoices = supplier.invoices.order_by("-invoice_date")[:10]
    outstanding = supplier.total_outstanding_debt()
    return render(
        request,
        "suppliers/supplier_detail.html",
        {
            "supplier": supplier,
            "notes": notes,
            "invoices": invoices,
            "outstanding": outstanding,
        },
    )


@login_required
@require_role("administrator", "storekeeper")
def supplier_create(request):
    form = SupplierForm(request.POST or None)
    if form.is_valid():
        sup = form.save()
        alog.log(
            request, "created", "suppliers", sup.code, f"Supplier '{sup.name}' created."
        )
        messages.success(request, f"Supplier '{sup.name}' created.")
        return redirect("suppliers:supplier_detail", pk=sup.pk)
    return render(
        request, "suppliers/supplier_form.html", {"form": form, "title": "Add Supplier"}
    )


@login_required
@require_role("administrator", "storekeeper")
def supplier_edit(request, pk):
    sup = get_object_or_404(Supplier, pk=pk)
    form = SupplierForm(request.POST or None, instance=sup)
    if form.is_valid():
        form.save()
        alog.log(
            request, "edited", "suppliers", sup.code, f"Supplier '{sup.name}' updated."
        )
        messages.success(request, "Supplier updated.")
        return redirect("suppliers:supplier_detail", pk=sup.pk)
    return render(
        request,
        "suppliers/supplier_form.html",
        {
            "form": form,
            "title": f"Edit {sup.name}",
            "supplier": sup,
        },
    )


@login_required
@require_role("administrator")
def supplier_toggle_status(request, pk):
    sup = get_object_or_404(Supplier, pk=pk)
    if request.method == "POST":
        sup.status = "inactive" if sup.status == "active" else "active"
        sup.save(update_fields=["status"])
        alog.log(
            request, "edited", "suppliers", sup.code, f"Supplier status → {sup.status}."
        )
        messages.success(request, f"Supplier set to {sup.status}.")
    return redirect("suppliers:supplier_detail", pk=pk)


# ── Supplier Delivery Notes ───────────────────────────────────────────────────


@login_required
@require_role("administrator", "storekeeper", "manager")
def delivery_note_list(request):
    qs = SupplierDeliveryNote.objects.select_related("supplier")
    status = request.GET.get("status", "")
    supplier_id = request.GET.get("supplier", "")
    if status:
        qs = qs.filter(status=status)
    if supplier_id:
        qs = qs.filter(supplier_id=supplier_id)
    paginator = Paginator(qs.order_by("-delivery_date"), 25)
    return render(
        request,
        "suppliers/delivery_note_list.html",
        {
            "page_obj": paginator.get_page(request.GET.get("page")),
            "filters": {"status": status, "supplier": supplier_id},
            "suppliers": Supplier.objects.filter(status="active").order_by("name"),
            "STATUS_CHOICES": SupplierDeliveryNote.STATUS_CHOICES,
        },
    )


@login_required
@require_role("administrator", "storekeeper", "manager")
def delivery_note_detail(request, pk):
    note = get_object_or_404(
        SupplierDeliveryNote.objects.select_related(
            "supplier", "created_by", "validated_by", "cancelled_by"
        ).prefetch_related("lines__raw_material"),
        pk=pk,
    )
    attachments = (
        DocumentAttachment.objects.get_for_object(note)
        if hasattr(DocumentAttachment.objects, "get_for_object")
        else _get_attachments(note)
    )
    return render(
        request,
        "suppliers/delivery_note_detail.html",
        {
            "note": note,
            "attachments": attachments,
        },
    )


@login_required
@require_role("administrator", "storekeeper")
def delivery_note_create(request):
    form = SupplierDeliveryNoteForm(request.POST or None, request.FILES or None)
    formset = SupplierDeliveryNoteLineFormSet(request.POST or None, prefix="lines")
    if form.is_valid() and formset.is_valid():
        with transaction.atomic():
            from core.utils import next_document_number

            note = form.save(commit=False)
            note.created_by = request.user
            note.note_number = next_document_number(
                "SDN", timezone.now().year, SupplierDeliveryNote, field="note_number"
            )
            note.save()
            formset.instance = note
            formset.save()
            note.recalculate_total()

            # Handle proof document upload (virtual form field → DocumentAttachment)
            proof_file = form.cleaned_data.get("proof_document")
            if proof_file:
                _attach_proof(note, proof_file, request.user)
                alog.log_attachment_uploaded(
                    request, "suppliers", note.note_number, proof_file.name
                )

        alog.log(
            request,
            "created",
            "suppliers",
            note.note_number,
            f"Supplier delivery note {note.note_number} created for {note.supplier.name}.",
        )
        messages.success(request, f"Delivery note {note.note_number} created.")
        return redirect("suppliers:delivery_note_detail", pk=note.pk)
    return render(
        request,
        "suppliers/delivery_note_form.html",
        {
            "form": form,
            "formset": formset,
            "title": "New Supplier Delivery Note",
        },
    )


@login_required
@require_role("administrator", "storekeeper")
def delivery_note_edit(request, pk):
    note = get_object_or_404(SupplierDeliveryNote, pk=pk, status="draft")
    form = SupplierDeliveryNoteForm(
        request.POST or None, request.FILES or None, instance=note
    )
    formset = SupplierDeliveryNoteLineFormSet(
        request.POST or None, instance=note, prefix="lines"
    )
    if form.is_valid() and formset.is_valid():
        with transaction.atomic():
            form.save()
            formset.save()
            note.recalculate_total()
            proof_file = form.cleaned_data.get("proof_document")
            if proof_file:
                _attach_proof(note, proof_file, request.user)
                alog.log_attachment_uploaded(
                    request, "suppliers", note.note_number, proof_file.name
                )
        alog.log(
            request, "edited", "suppliers", note.note_number, "Delivery note updated."
        )
        messages.success(request, "Delivery note updated.")
        return redirect("suppliers:delivery_note_detail", pk=note.pk)
    return render(
        request,
        "suppliers/delivery_note_form.html",
        {
            "form": form,
            "formset": formset,
            "title": f"Edit {note.note_number}",
            "note": note,
        },
    )


@login_required
@require_role("administrator", "storekeeper")
def delivery_note_validate(request, pk):
    """
    Draft → Validated.
    Rule 23: high-value notes require a proof document attachment.
    Signal handles stock update.
    """
    note = get_object_or_404(SupplierDeliveryNote, pk=pk, status="draft")
    if request.method == "POST":
        settings = Settings.load()
        # Rule 23 — block validation without proof if above threshold
        if note.total_value > settings.high_value_delivery_threshold:
            has_proof = _get_attachments(note).exists()
            if not has_proof:
                messages.error(
                    request,
                    f"This delivery note exceeds the high-value threshold "
                    f"({settings.high_value_delivery_threshold} {settings.operating_currency}). "
                    "A proof document must be attached before validation.",
                )
                return redirect("suppliers:delivery_note_detail", pk=pk)

        note.status = "validated"
        note.validated_by = request.user
        note.validated_at = timezone.now()
        note.save(update_fields=["status", "validated_by", "validated_at"])
        # Stock update is handled by the post_save signal in suppliers/signals.py
        alog.log_validated(
            request,
            "suppliers",
            note.note_number,
            f"Delivery note {note.note_number} validated. Stock updated.",
            proof="yes" if _get_attachments(note).exists() else "no",
        )
        messages.success(
            request, f"Delivery note {note.note_number} validated. Stock updated."
        )
    return redirect("suppliers:delivery_note_detail", pk=pk)


@login_required
@require_role("administrator")
def delivery_note_cancel(request, pk):
    note = get_object_or_404(SupplierDeliveryNote, pk=pk)
    if note.status == "cancelled":
        messages.error(request, "Already cancelled.")
        return redirect("suppliers:delivery_note_detail", pk=pk)
    if request.method == "POST":
        prev = note.status
        note.status = "cancelled"
        note.cancelled_by = request.user
        note.cancelled_at = timezone.now()
        note.save(update_fields=["status", "cancelled_by", "cancelled_at"])
        # Stock reversal handled by signal (validated → cancelled)
        alog.log_cancelled(request, "suppliers", note.note_number, prev)
        messages.warning(request, f"Delivery note {note.note_number} cancelled.")
    return redirect("suppliers:delivery_note_detail", pk=pk)


# ── Supplier Invoices ─────────────────────────────────────────────────────────


@login_required
@require_role("administrator", "accountant", "manager")
def invoice_list(request):
    qs = SupplierInvoice.objects.select_related("supplier")
    status = request.GET.get("status", "")
    supplier_id = request.GET.get("supplier", "")
    if status:
        qs = qs.filter(status=status)
    if supplier_id:
        qs = qs.filter(supplier_id=supplier_id)
    paginator = Paginator(qs.order_by("-invoice_date"), 25)
    return render(
        request,
        "suppliers/invoice_list.html",
        {
            "page_obj": paginator.get_page(request.GET.get("page")),
            "filters": {"status": status, "supplier": supplier_id},
            "suppliers": Supplier.objects.filter(status="active").order_by("name"),
            "STATUS_CHOICES": SupplierInvoice.STATUS_CHOICES,
        },
    )


@login_required
@require_role("administrator", "accountant", "manager")
def invoice_detail(request, pk):
    invoice = get_object_or_404(
        SupplierInvoice.objects.select_related(
            "supplier", "created_by"
        ).prefetch_related(
            "delivery_notes", "payments", "fifo_allocations__account_payment"
        ),
        pk=pk,
    )
    receipts = PurchaseReceipt.objects.filter(
        supplier_payment__invoice=invoice
    ) | PurchaseReceipt.objects.filter(account_payment__allocations__invoice=invoice)
    return render(
        request,
        "suppliers/invoice_detail.html",
        {
            "invoice": invoice,
            "receipts": receipts.distinct(),
        },
    )


@login_required
@require_role("administrator", "accountant")
def invoice_create(request):
    form = SupplierInvoiceForm(request.POST or None)
    if form.is_valid():
        with transaction.atomic():
            invoice = form.save(commit=False)
            invoice.created_by = request.user
            invoice.balance_due = invoice.total_amount
            invoice.save()
            form.save_m2m()
        alog.log(
            request,
            "created",
            "suppliers",
            invoice.invoice_number,
            f"Supplier invoice {invoice.invoice_number} created.",
        )
        messages.success(request, f"Invoice {invoice.invoice_number} created.")
        return redirect("suppliers:invoice_detail", pk=invoice.pk)
    return render(
        request,
        "suppliers/invoice_form.html",
        {"form": form, "title": "New Supplier Invoice"},
    )


@login_required
@require_role("administrator", "accountant")
def invoice_issue(request, pk):
    """Draft → Issued."""
    invoice = get_object_or_404(SupplierInvoice, pk=pk, status="draft")
    if request.method == "POST":
        invoice.status = "issued"
        invoice.save(update_fields=["status"])
        alog.log(
            request,
            "issued",
            "suppliers",
            invoice.invoice_number,
            f"Supplier invoice {invoice.invoice_number} issued.",
        )
        messages.success(request, f"Invoice {invoice.invoice_number} issued.")
    return redirect("suppliers:invoice_detail", pk=pk)


@login_required
@require_role("administrator")
def invoice_cancel(request, pk):
    invoice = get_object_or_404(SupplierInvoice, pk=pk)
    if invoice.status == "paid":
        messages.error(request, "Paid invoices cannot be cancelled.")
        return redirect("suppliers:invoice_detail", pk=pk)
    if request.method == "POST":
        prev = invoice.status
        invoice.status = "cancelled"
        invoice.save(update_fields=["status"])
        alog.log_cancelled(request, "suppliers", invoice.invoice_number, prev)
        messages.warning(request, "Invoice cancelled.")
    return redirect("suppliers:invoice_detail", pk=pk)


# ── Mode 1: Per-Invoice Payment ───────────────────────────────────────────────


@login_required
@require_role("administrator", "accountant", "manager")
def payment_list(request):
    qs = SupplierPayment.objects.select_related("invoice__supplier", "created_by")
    status = request.GET.get("status", "")
    if status:
        qs = qs.filter(status=status)
    paginator = Paginator(qs.order_by("-payment_date"), 25)
    return render(
        request,
        "suppliers/payment_list.html",
        {
            "page_obj": paginator.get_page(request.GET.get("page")),
            "filters": {"status": status},
        },
    )


@login_required
@require_role("administrator", "accountant")
def payment_create(request):
    """
    Pre-filter to a specific invoice if ?invoice=<pk> is passed.
    """
    invoice_pk = request.GET.get("invoice")
    initial = {}
    if invoice_pk:
        try:
            initial["invoice"] = SupplierInvoice.objects.get(pk=invoice_pk)
        except SupplierInvoice.DoesNotExist:
            pass

    form = SupplierPaymentForm(
        request.POST or None, request.FILES or None, initial=initial
    )
    if form.is_valid():
        payment = form.save(commit=False)
        payment.created_by = request.user
        payment.save()
        alog.log_payment(
            request,
            "suppliers",
            payment.invoice.invoice_number,
            payment.amount_paid,
            payment.payment_method,
        )
        messages.success(
            request, "Payment recorded. Apply it to update the invoice balance."
        )
        return redirect("suppliers:payment_detail", pk=payment.pk)
    return render(
        request,
        "suppliers/payment_form.html",
        {"form": form, "title": "Record Payment"},
    )


@login_required
@require_role("administrator", "accountant", "manager")
def payment_detail(request, pk):
    payment = get_object_or_404(
        SupplierPayment.objects.select_related("invoice__supplier", "created_by"), pk=pk
    )
    receipt = PurchaseReceipt.objects.filter(supplier_payment=payment).first()
    return render(
        request,
        "suppliers/payment_detail.html",
        {
            "payment": payment,
            "receipt": receipt,
        },
    )


@login_required
@require_role("administrator", "accountant")
def payment_apply(request, pk):
    """Draft → Applied. Signal auto-generates PurchaseReceipt."""
    payment = get_object_or_404(SupplierPayment, pk=pk, status="draft")
    if request.method == "POST":
        payment.status = "applied"
        payment.save(update_fields=["status"])
        alog.log(
            request,
            "paid",
            "suppliers",
            payment.invoice.invoice_number,
            f"Payment of {payment.amount_paid} applied to {payment.invoice.invoice_number}.",
        )
        messages.success(request, "Payment applied. Invoice balance updated.")
    return redirect("suppliers:payment_detail", pk=pk)


@login_required
@require_role("administrator")
def payment_cancel(request, pk):
    payment = get_object_or_404(SupplierPayment, pk=pk, status="applied")
    if request.method == "POST":
        payment.status = "cancelled"
        payment.save(update_fields=["status"])
        alog.log_cancelled(request, "suppliers", f"PAYMENT-{payment.pk}", "applied")
        messages.warning(request, "Payment cancelled. Invoice balance restored.")
    return redirect("suppliers:payment_detail", pk=pk)


# ── Mode 2: FIFO Settlement ───────────────────────────────────────────────────


@login_required
@require_role("administrator", "accountant", "manager")
def settlement_list(request):
    qs = SupplierAccountPayment.objects.select_related("supplier")
    status = request.GET.get("status", "")
    if status:
        qs = qs.filter(status=status)
    paginator = Paginator(qs.order_by("-payment_date"), 25)
    return render(
        request,
        "suppliers/settlement_list.html",
        {
            "page_obj": paginator.get_page(request.GET.get("page")),
            "filters": {"status": status},
        },
    )


@login_required
@require_role("administrator", "accountant")
def settlement_create(request):
    """
    Rule 28 — form blocks amount > outstanding debt.
    Shows FIFO preview before submission.
    """
    supplier_pk = request.GET.get("supplier")
    supplier_instance = None
    if supplier_pk:
        try:
            supplier_instance = Supplier.objects.get(pk=supplier_pk)
        except Supplier.DoesNotExist:
            pass

    form = SupplierAccountPaymentForm(
        request.POST or None,
        request.FILES or None,
        supplier_instance=supplier_instance,
    )
    preview = None
    if form.is_valid():
        supplier = form.cleaned_data.get("supplier") or supplier_instance
        amount = form.cleaned_data["total_amount"]
        preview = compute_fifo_allocation(supplier, amount)

        if "confirm" in request.POST:
            with transaction.atomic():
                from core.utils import next_document_number

                settlement = form.save(commit=False)
                settlement.created_by = request.user
                settlement.payment_number = next_document_number(
                    "SAP",
                    timezone.now().year,
                    SupplierAccountPayment,
                    field="payment_number",
                )
                settlement.save()
                apply_fifo_allocation(settlement)

            alog.log_fifo_settlement(
                request,
                settlement.payment_number,
                settlement.supplier.name,
                settlement.total_amount,
                [line.invoice_number for line in preview.lines],
            )
            messages.success(
                request,
                f"FIFO settlement {settlement.payment_number} saved. Apply when ready.",
            )
            return redirect("suppliers:settlement_detail", pk=settlement.pk)
        # First submit: show preview; require second submit with confirm flag
    return render(
        request,
        "suppliers/settlement_form.html",
        {
            "form": form,
            "title": "New FIFO Settlement",
            "preview": preview,
            "outstanding_invoices": (
                supplier_outstanding_invoices(supplier_instance)
                if supplier_instance
                else []
            ),
        },
    )


@login_required
@require_role("administrator", "accountant", "manager")
def settlement_detail(request, pk):
    settlement = get_object_or_404(
        SupplierAccountPayment.objects.select_related(
            "supplier", "created_by"
        ).prefetch_related("allocations__invoice"),
        pk=pk,
    )
    receipt = PurchaseReceipt.objects.filter(account_payment=settlement).first()
    return render(
        request,
        "suppliers/settlement_detail.html",
        {
            "settlement": settlement,
            "receipt": receipt,
        },
    )


@login_required
@require_role("administrator", "accountant")
def settlement_apply(request, pk):
    """Draft → Applied. Signal generates receipt and recalculates invoice balances."""
    settlement = get_object_or_404(SupplierAccountPayment, pk=pk, status="draft")
    if request.method == "POST":
        settlement.status = "applied"
        settlement.save(update_fields=["status"])
        alog.log(
            request,
            "fifo_settlement_applied",
            "suppliers",
            settlement.payment_number,
            f"FIFO settlement {settlement.payment_number} applied.",
        )
        messages.success(request, "Settlement applied. Invoice balances updated.")
    return redirect("suppliers:settlement_detail", pk=pk)


@login_required
@require_role("administrator")
def settlement_cancel(request, pk):
    settlement = get_object_or_404(SupplierAccountPayment, pk=pk, status="applied")
    if request.method == "POST":
        settlement.status = "cancelled"
        settlement.save(update_fields=["status"])
        alog.log(
            request,
            "fifo_settlement_cancelled",
            "suppliers",
            settlement.payment_number,
            f"FIFO settlement {settlement.payment_number} cancelled.",
        )
        messages.warning(request, "Settlement cancelled. Invoice balances restored.")
    return redirect("suppliers:settlement_detail", pk=pk)


# ── Proof Documents ───────────────────────────────────────────────────────────


@login_required
@require_role("administrator", "storekeeper", "accountant")
def attachment_upload(request, note_pk):
    note = get_object_or_404(SupplierDeliveryNote, pk=note_pk)
    if request.method == "POST" and request.FILES.get("file"):
        f = request.FILES["file"]
        _attach_proof(
            note, f, request.user, description=request.POST.get("description", "")
        )
        alog.log_attachment_uploaded(request, "suppliers", note.note_number, f.name)
        messages.success(request, "Document attached.")
    return redirect("suppliers:delivery_note_detail", pk=note_pk)


@login_required
@require_role("administrator")
def attachment_delete(request, pk):
    attach = get_object_or_404(DocumentAttachment, pk=pk)
    # Capture reference before delete for audit log
    from django.contrib.contenttypes.models import ContentType

    ref = str(attach.content_object) if attach.content_object else str(attach.pk)
    fname = attach.filename or attach.file.name
    if request.method == "POST":
        attach.delete()
        alog.log_attachment_deleted(request, "suppliers", ref, fname)
        messages.success(request, "Attachment deleted.")
    return redirect(request.META.get("HTTP_REFERER", "suppliers:delivery_note_list"))


# ── Purchase Receipts ─────────────────────────────────────────────────────────


@login_required
@require_role("administrator", "accountant", "manager")
def receipt_detail(request, pk):
    receipt = get_object_or_404(
        PurchaseReceipt.objects.select_related(
            "supplier", "supplier_payment__invoice", "account_payment"
        ),
        pk=pk,
    )
    return render(request, "suppliers/receipt_detail.html", {"receipt": receipt})


# ── Helpers ───────────────────────────────────────────────────────────────────


def _attach_proof(obj, file_obj, user, description="Proof document"):
    from django.contrib.contenttypes.models import ContentType

    DocumentAttachment.objects.create(
        content_type=ContentType.objects.get_for_model(obj),
        object_id=obj.pk,
        file=file_obj,
        filename=file_obj.name,
        uploaded_by=user,
        description=description,
    )


def _get_attachments(obj):
    from django.contrib.contenttypes.models import ContentType

    ct = ContentType.objects.get_for_model(obj)
    return DocumentAttachment.objects.filter(content_type=ct, object_id=obj.pk)
