"""
Suppliers views — function-based only.
"""

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from decimal import Decimal
from .models import (
    Supplier, SupplierDeliveryNote, SupplierDeliveryNoteLine,
    SupplierInvoice, SupplierPayment, SupplierAccountPayment,
    SupplierAccountPaymentAllocation, PurchaseReceipt,
)
from .forms import (
    SupplierForm, SupplierDeliveryNoteForm, SupplierDeliveryNoteLineForm,
    SupplierInvoiceForm, SupplierPaymentForm, SupplierAccountPaymentForm,
)
from inventory.models import RawMaterial
from core.models import Settings, DocumentAttachment
from audit_logs.models import AuditLog
from core.utils import get_client_ip


# ─── Supplier CRUD ───

@login_required
def supplier_list(request):
    suppliers = Supplier.objects.all()
    return render(request, 'suppliers/supplier_list.html', {'suppliers': suppliers})


@login_required
def supplier_create(request):
    if request.method == 'POST':
        form = SupplierForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Supplier created successfully.')
            return redirect('supplier_list')
    else:
        form = SupplierForm()
    return render(request, 'suppliers/supplier_form.html', {'form': form})


@login_required
def supplier_edit(request, pk):
    supplier = get_object_or_404(Supplier, pk=pk)
    if request.method == 'POST':
        form = SupplierForm(request.POST, instance=supplier)
        if form.is_valid():
            form.save()
            messages.success(request, 'Supplier updated successfully.')
            return redirect('supplier_list')
    else:
        form = SupplierForm(instance=supplier)
    return render(request, 'suppliers/supplier_form.html', {'form': form, 'supplier': supplier})


@login_required
def supplier_detail(request, pk):
    supplier = get_object_or_404(Supplier, pk=pk)
    outstanding_invoices = supplier.invoices.filter(status__in=['issued', 'partially_paid']).order_by('invoice_date')
    return render(request, 'suppliers/supplier_detail.html', {
        'supplier': supplier,
        'outstanding_invoices': outstanding_invoices,
    })


# ─── Supplier Delivery Notes ───

@login_required
def supplier_delivery_note_list(request):
    notes = SupplierDeliveryNote.objects.select_related('supplier').all()
    return render(request, 'suppliers/delivery_note_list.html', {'notes': notes})


@login_required
def supplier_delivery_note_create(request):
    if request.method == 'POST':
        form = SupplierDeliveryNoteForm(request.POST)
        if form.is_valid():
            note = form.save(commit=False)
            note.status = 'draft'
            note.save()
            messages.success(request, 'Delivery note created. Add line items.')
            return redirect('supplier_delivery_note_edit', pk=note.pk)
    else:
        form = SupplierDeliveryNoteForm()
    return render(request, 'suppliers/delivery_note_form.html', {'form': form})


@login_required
def supplier_delivery_note_edit(request, pk):
    note = get_object_or_404(SupplierDeliveryNote, pk=pk)
    if note.status != 'draft':
        messages.error(request, 'Only draft delivery notes can be edited.')
        return redirect('supplier_delivery_note_detail', pk=pk)
    if request.method == 'POST':
        form = SupplierDeliveryNoteForm(request.POST, instance=note)
        if form.is_valid():
            form.save()
            messages.success(request, 'Delivery note updated.')
            return redirect('supplier_delivery_note_detail', pk=pk)
    else:
        form = SupplierDeliveryNoteForm(instance=note)
    lines = note.lines.select_related('raw_material').all()
    return render(request, 'suppliers/delivery_note_form.html', {
        'form': form, 'note': note, 'lines': lines,
    })


@login_required
def supplier_delivery_note_add_line(request, pk):
    note = get_object_or_404(SupplierDeliveryNote, pk=pk)
    if note.status != 'draft':
        messages.error(request, 'Cannot add lines to a non-draft note.')
        return redirect('supplier_delivery_note_detail', pk=pk)
    if request.method == 'POST':
        form = SupplierDeliveryNoteLineForm(request.POST)
        if form.is_valid():
            line = form.save(commit=False)
            line.delivery_note = note
            line.save()
            note.recalculate_total()
            messages.success(request, 'Line item added.')
            return redirect('supplier_delivery_note_edit', pk=pk)
    else:
        form = SupplierDeliveryNoteLineForm()
    return render(request, 'suppliers/delivery_note_line_form.html', {'form': form, 'note': note})


@login_required
def supplier_delivery_note_validate(request, pk):
    note = get_object_or_404(SupplierDeliveryNote, pk=pk)
    if request.method != 'POST':
        return redirect('supplier_delivery_note_detail', pk=pk)
    if note.status != 'draft':
        messages.error(request, 'Only draft notes can be validated.')
        return redirect('supplier_delivery_note_detail', pk=pk)
    if note.lines.count() == 0:
        messages.error(request, 'Cannot validate a delivery note with no line items.')
        return redirect('supplier_delivery_note_detail', pk=pk)

    settings = Settings.load()
    attachments = DocumentAttachment.objects.filter(
        content_type__model='supplierdeliverynote', object_id=note.pk
    )

    if note.total_value > settings.high_value_delivery_threshold and attachments.count() == 0:
        messages.error(request, 'High-value delivery note requires a proof document before validation.')
        return redirect('supplier_delivery_note_detail', pk=pk)

    if attachments.count() == 0:
        AuditLog.log_event(
            user=request.user, event_type='validated_without_proof', module='suppliers',
            record_reference=note.note_number,
            action_taken=f'Supplier delivery note {note.note_number} validated without proof document',
            ip_address=get_client_ip(request), proof_document='No',
        )

    with transaction.atomic():
        note.status = 'validated'
        note.validated_by = request.user
        note.validated_at = timezone.now()
        note.save()

        for line in note.lines.select_related('raw_material'):
            material = line.raw_material
            material.current_stock += line.quantity_received
            material.save(update_fields=['current_stock'])

    AuditLog.log_event(
        user=request.user, event_type='validated', module='suppliers',
        record_reference=note.note_number,
        action_taken=f'Supplier delivery note {note.note_number} validated by {request.user.username}',
        ip_address=get_client_ip(request),
    )
    messages.success(request, 'Delivery note validated and stock updated.')
    return redirect('supplier_delivery_note_detail', pk=pk)


@login_required
def supplier_delivery_note_cancel(request, pk):
    note = get_object_or_404(SupplierDeliveryNote, pk=pk)
    if request.method != 'POST':
        return redirect('supplier_delivery_note_detail', pk=pk)
    if not request.user.profile.is_administrator():
        messages.error(request, 'Only Administrators can cancel validated delivery notes.')
        return redirect('supplier_delivery_note_detail', pk=pk)
    if note.status != 'validated':
        messages.error(request, 'Only validated notes can be cancelled.')
        return redirect('supplier_delivery_note_detail', pk=pk)

    with transaction.atomic():
        for line in note.lines.select_related('raw_material'):
            material = line.raw_material
            material.current_stock -= line.quantity_received
            material.save(update_fields=['current_stock'])
        note.status = 'cancelled'
        note.cancelled_by = request.user
        note.cancelled_at = timezone.now()
        note.save()

    AuditLog.log_event(
        user=request.user, event_type='cancelled', module='suppliers',
        record_reference=note.note_number,
        action_taken=f'Supplier delivery note {note.note_number} cancelled by Administrator',
        ip_address=get_client_ip(request),
    )
    messages.success(request, 'Delivery note cancelled and stock reversed.')
    return redirect('supplier_delivery_note_list')


@login_required
def supplier_delivery_note_detail(request, pk):
    note = get_object_or_404(SupplierDeliveryNote, pk=pk)
    attachments = DocumentAttachment.objects.filter(
        content_type__model='supplierdeliverynote', object_id=note.pk
    )
    return render(request, 'suppliers/delivery_note_detail.html', {
        'note': note, 'attachments': attachments,
    })


@login_required
def supplier_delivery_note_attach(request, pk):
    note = get_object_or_404(SupplierDeliveryNote, pk=pk)
    if request.method == 'POST':
        file = request.FILES.get('file')
        if file:
            from django.contrib.contenttypes.models import ContentType
            ct = ContentType.objects.get_for_model(SupplierDeliveryNote)
            DocumentAttachment.objects.create(
                content_type=ct, object_id=note.pk,
                file=file, filename=file.name,
                uploaded_by=request.user,
            )
            messages.success(request, 'Document attached.')
        return redirect('supplier_delivery_note_detail', pk=pk)
    return render(request, 'suppliers/delivery_note_attach.html', {'note': note})


# ─── Supplier Invoices ───

@login_required
def supplier_invoice_list(request):
    invoices = SupplierInvoice.objects.select_related('supplier').all()
    return render(request, 'suppliers/invoice_list.html', {'invoices': invoices})


@login_required
def supplier_invoice_create(request):
    if request.method == 'POST':
        form = SupplierInvoiceForm(request.POST)
        if form.is_valid():
            invoice = form.save(commit=False)
            invoice.created_by = request.user
            invoice.balance_due = invoice.total_amount
            invoice.save()
            form.save_m2m()
            messages.success(request, 'Supplier invoice created.')
            return redirect('supplier_invoice_list')
    else:
        form = SupplierInvoiceForm()
    return render(request, 'suppliers/invoice_form.html', {'form': form})


@login_required
def supplier_invoice_detail(request, pk):
    invoice = get_object_or_404(SupplierInvoice, pk=pk)
    payments = invoice.payments.filter(status='applied')
    allocations = invoice.fifo_allocations.filter(account_payment__status='applied')
    return render(request, 'suppliers/invoice_detail.html', {
        'invoice': invoice, 'payments': payments, 'allocations': allocations,
    })


# ─── Per-Invoice Supplier Payments ───

@login_required
def supplier_payment_create(request, invoice_pk):
    invoice = get_object_or_404(SupplierInvoice, pk=invoice_pk)
    if request.method == 'POST':
        form = SupplierPaymentForm(request.POST, request.FILES)
        if form.is_valid():
            payment = form.save(commit=False)
            payment.invoice = invoice
            payment.created_by = request.user
            payment.status = 'applied'
            payment.save()
            invoice.recalculate_balance()
            messages.success(request, 'Payment recorded successfully.')
            return redirect('supplier_invoice_detail', pk=invoice.pk)
    else:
        form = SupplierPaymentForm()
    return render(request, 'suppliers/payment_form.html', {'form': form, 'invoice': invoice})


# ─── FIFO Supplier Account Settlement ───

@login_required
def supplier_settlement_create(request, supplier_pk):
    supplier = get_object_or_404(Supplier, pk=supplier_pk)
    outstanding = supplier.invoices.filter(status__in=['issued', 'partially_paid']).order_by('invoice_date', 'invoice_number')
    total_debt = sum(i.balance_due for i in outstanding)

    if request.method == 'POST':
        form = SupplierAccountPaymentForm(request.POST, request.FILES)
        if form.is_valid():
            payment = form.save(commit=False)
            payment.supplier = supplier
            payment.created_by = request.user
            payment.status = 'applied'

            if payment.total_amount > total_debt:
                messages.error(request, 'Payment amount cannot exceed total outstanding debt.')
                return redirect('supplier_detail', pk=supplier.pk)

            if not payment.proof_document:
                messages.error(request, 'Proof document is mandatory for supplier settlement.')
                return redirect('supplier_detail', pk=supplier.pk)

            with transaction.atomic():
                payment.save()
                remaining = payment.total_amount
                touched_invoices = []
                for inv in outstanding:
                    if remaining <= 0:
                        break
                    apply_amount = min(remaining, inv.balance_due)
                    SupplierAccountPaymentAllocation.objects.create(
                        account_payment=payment,
                        invoice=inv,
                        amount_applied=apply_amount,
                    )
                    remaining -= apply_amount
                    touched_invoices.append(inv)

                for inv in touched_invoices:
                    inv.recalculate_balance()

            # Generate purchase receipt
            _generate_purchase_receipt(payment)

            AuditLog.log_event(
                user=request.user, event_type='fifo_settlement_applied', module='suppliers',
                record_reference=payment.payment_number,
                action_taken=f'FIFO settlement {payment.payment_number} applied to {supplier.name}',
                ip_address=get_client_ip(request),
            )
            messages.success(request, 'Supplier account settlement applied successfully.')
            return redirect('supplier_detail', pk=supplier.pk)
    else:
        form = SupplierAccountPaymentForm()

    # Build preview rows for GET (displayed in template via context)
    preview_rows = []
    return render(request, 'suppliers/settlement_form.html', {
        'form': form, 'supplier': supplier,
        'outstanding_invoices': outstanding,
        'total_debt': total_debt,
    })


@login_required
def supplier_settlement_preview_api(request, supplier_pk):
    """AJAX endpoint: return JSON preview of FIFO allocation for a given amount."""
    supplier = get_object_or_404(Supplier, pk=supplier_pk)
    amount = request.GET.get('amount')
    try:
        amount = Decimal(amount)
    except Exception:
        return JsonResponse({'error': 'Invalid amount'}, status=400)

    outstanding = supplier.invoices.filter(status__in=['issued', 'partially_paid']).order_by('invoice_date', 'invoice_number')
    total_debt = sum(i.balance_due for i in outstanding)

    rows = []
    remaining = amount
    for inv in outstanding:
        if remaining <= 0:
            break
        apply_amount = min(remaining, inv.balance_due)
        remaining -= apply_amount
        rows.append({
            'invoice_number': inv.invoice_number,
            'invoice_date': inv.invoice_date.isoformat(),
            'balance_due': str(inv.balance_due),
            'amount_applied': str(apply_amount),
            'remaining_balance': str(inv.balance_due - apply_amount),
        })

    return JsonResponse({
        'total_debt': str(total_debt),
        'payment_amount': str(amount),
        'rows': rows,
        'remaining_after': str(remaining),
    })


@login_required
def supplier_settlement_cancel(request, pk):
    payment = get_object_or_404(SupplierAccountPayment, pk=pk)
    if request.method != 'POST':
        return redirect('supplier_detail', pk=payment.supplier.pk)
    if not request.user.profile.is_administrator():
        messages.error(request, 'Only Administrators can cancel settlements.')
        return redirect('supplier_detail', pk=payment.supplier.pk)
    if payment.status != 'applied':
        messages.error(request, 'Only applied settlements can be cancelled.')
        return redirect('supplier_detail', pk=payment.supplier.pk)

    with transaction.atomic():
        for alloc in payment.allocations.all():
            alloc.invoice.recalculate_balance()
        payment.status = 'cancelled'
        payment.save()
        # Void receipt
        if hasattr(payment, 'purchase_receipt'):
            payment.purchase_receipt.status = 'voided'
            payment.purchase_receipt.save()

    AuditLog.log_event(
        user=request.user, event_type='fifo_settlement_cancelled', module='suppliers',
        record_reference=payment.payment_number,
        action_taken=f'FIFO settlement {payment.payment_number} cancelled by Administrator',
        ip_address=get_client_ip(request),
    )
    messages.success(request, 'Settlement cancelled and invoice balances restored.')
    return redirect('supplier_detail', pk=payment.supplier.pk)


# ─── Purchase Receipt Views (Printable) ───

@login_required
def purchase_receipt_print(request, pk):
    receipt = get_object_or_404(PurchaseReceipt, pk=pk)
    company = Settings.load()
    context = {
        'receipt': receipt,
        'company': company,
    }
    return render(request, 'suppliers/purchase_receipt_print.html', context)


# ─── Helpers ───

def _generate_purchase_receipt(payment):
    from django.contrib.contenttypes.models import ContentType
    ct = ContentType.objects.get_for_model(SupplierAccountPayment)
    # Determine receipt number
    year = timezone.now().year
    last = PurchaseReceipt.objects.filter(receipt_number__startswith=f'PR-{year}-').order_by('receipt_number').last()
    if last:
        try:
            last_num = int(last.receipt_number.split('-')[-1])
        except ValueError:
            last_num = 0
    else:
        last_num = 0
    receipt_number = f"PR-{year}-{last_num + 1:04d}"

    receipt = PurchaseReceipt.objects.create(
        receipt_number=receipt_number,
        receipt_date=payment.payment_date,
        supplier=payment.supplier,
        account_payment=payment,
        total_amount_paid=payment.total_amount,
        payment_method=payment.payment_method,
        bank_reference=payment.bank_reference,
        notes=payment.notes,
    )
    return receipt
