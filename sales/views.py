"""
Sales views.
"""

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.utils import timezone
from django.http import JsonResponse
from decimal import Decimal
from .models import (
    ClientDeliveryNote, ClientDeliveryNoteLine,
    ClientInvoice, ClientInvoiceLine, ClientPayment, SalesReceipt,
)
from .forms import (
    ClientDeliveryNoteForm, ClientDeliveryNoteLineForm,
    ClientInvoiceForm, ClientPaymentForm,
)
from inventory.models import FinishedProduct, StockMovement
from core.models import Settings
from audit_logs.models import AuditLog
from core.utils import get_client_ip


# ─── Client Delivery Notes ───

@login_required
def client_delivery_note_list(request):
    notes = ClientDeliveryNote.objects.select_related('client').all()
    return render(request, 'sales/delivery_note_list.html', {'notes': notes})


@login_required
def client_delivery_note_create(request):
    if request.method == 'POST':
        form = ClientDeliveryNoteForm(request.POST)
        if form.is_valid():
            note = form.save(commit=False)
            note.status = 'draft'
            note.created_by = request.user
            note.save()
            messages.success(request, 'Client delivery note created. Add line items.')
            return redirect('client_delivery_note_edit', pk=note.pk)
    else:
        form = ClientDeliveryNoteForm()
    return render(request, 'sales/delivery_note_form.html', {'form': form})


@login_required
def client_delivery_note_edit(request, pk):
    note = get_object_or_404(ClientDeliveryNote, pk=pk)
    if note.status != 'draft':
        messages.error(request, 'Only draft delivery notes can be edited.')
        return redirect('client_delivery_note_detail', pk=pk)
    if request.method == 'POST':
        form = ClientDeliveryNoteForm(request.POST, instance=note)
        if form.is_valid():
            form.save()
            messages.success(request, 'Delivery note updated.')
            return redirect('client_delivery_note_detail', pk=pk)
    else:
        form = ClientDeliveryNoteForm(instance=note)
    lines = note.lines.select_related('product').all()
    return render(request, 'sales/delivery_note_form.html', {'form': form, 'note': note, 'lines': lines})


@login_required
def client_delivery_note_add_line(request, pk):
    note = get_object_or_404(ClientDeliveryNote, pk=pk)
    if note.status != 'draft':
        messages.error(request, 'Cannot add lines to a non-draft note.')
        return redirect('client_delivery_note_detail', pk=pk)
    if request.method == 'POST':
        form = ClientDeliveryNoteLineForm(request.POST)
        if form.is_valid():
            line = form.save(commit=False)
            line.delivery_note = note
            line.save()
            note.recalculate_total()
            messages.success(request, 'Line item added.')
            return redirect('client_delivery_note_edit', pk=pk)
    else:
        form = ClientDeliveryNoteLineForm()
    return render(request, 'sales/delivery_note_line_form.html', {'form': form, 'note': note})


@login_required
def client_delivery_note_detail(request, pk):
    note = get_object_or_404(ClientDeliveryNote, pk=pk)
    lines = note.lines.select_related('product').all()
    invoices = note.invoices.all()
    return render(request, 'sales/delivery_note_detail.html', {
        'note': note, 'lines': lines, 'invoices': invoices,
    })


@login_required
def client_delivery_note_confirm(request, pk):
    note = get_object_or_404(ClientDeliveryNote, pk=pk)
    if request.method != 'POST':
        return redirect('client_delivery_note_detail', pk=pk)
    if note.status != 'draft':
        messages.error(request, 'Only draft notes can be confirmed.')
        return redirect('client_delivery_note_detail', pk=pk)
    note.status = 'confirmed'
    note.save()
    messages.success(request, 'Delivery note confirmed.')
    return redirect('client_delivery_note_detail', pk=pk)


@login_required
def client_delivery_note_dispatch(request, pk):
    note = get_object_or_404(ClientDeliveryNote, pk=pk)
    if request.method != 'POST':
        return redirect('client_delivery_note_detail', pk=pk)
    if note.status not in ('draft', 'confirmed'):
        messages.error(request, 'Only draft or confirmed notes can be dispatched.')
        return redirect('client_delivery_note_detail', pk=pk)

    # Stock check
    for line in note.lines.select_related('product'):
        if not note.is_return and line.quantity > line.product.current_stock:
            messages.error(request, f'Insufficient stock for {line.product.name}. Available: {line.product.current_stock}')
            return redirect('client_delivery_note_detail', pk=pk)

    with transaction.atomic():
        for line in note.lines.select_related('product'):
            product = line.product
            if note.is_return:
                product.current_stock += line.quantity
                mv_type = 'return'
            else:
                product.current_stock -= line.quantity
                mv_type = 'delivery_dispatch'
            product.save(update_fields=['current_stock'])
            StockMovement.objects.create(
                finished_product=product,
                movement_type=mv_type,
                quantity=line.quantity if note.is_return else -line.quantity,
                reference_document=note.note_number,
                balance_after=product.current_stock,
            )
        note.status = 'dispatched'
        note.dispatched_by = request.user
        note.dispatched_at = timezone.now()
        note.save()

    messages.success(request, 'Delivery note dispatched and stock updated.')
    return redirect('client_delivery_note_detail', pk=pk)


@login_required
def client_delivery_note_deliver(request, pk):
    note = get_object_or_404(ClientDeliveryNote, pk=pk)
    if request.method != 'POST':
        return redirect('client_delivery_note_detail', pk=pk)
    if note.status != 'dispatched':
        messages.error(request, 'Only dispatched notes can be marked as delivered.')
        return redirect('client_delivery_note_detail', pk=pk)
    note.status = 'delivered'
    note.save()
    messages.success(request, 'Delivery note marked as delivered.')
    return redirect('client_delivery_note_detail', pk=pk)


@login_required
def client_delivery_note_cancel(request, pk):
    note = get_object_or_404(ClientDeliveryNote, pk=pk)
    if request.method != 'POST':
        return redirect('client_delivery_note_detail', pk=pk)
    if not request.user.profile.is_administrator():
        messages.error(request, 'Only Administrators can cancel delivery notes.')
        return redirect('client_delivery_note_detail', pk=pk)

    # Reverse stock if already dispatched
    if note.status in ('dispatched', 'delivered', 'invoiced'):
        for line in note.lines.select_related('product'):
            product = line.product
            if note.is_return:
                product.current_stock -= line.quantity
                mv_type = 'return_reversed'
            else:
                product.current_stock += line.quantity
                mv_type = 'delivery_dispatch_reversed'
            product.save(update_fields=['current_stock'])
            StockMovement.objects.create(
                finished_product=product,
                movement_type=mv_type,
                quantity=-line.quantity if note.is_return else line.quantity,
                reference_document=note.note_number,
                balance_after=product.current_stock,
            )
    note.status = 'cancelled'
    note.save()
    messages.success(request, 'Delivery note cancelled.')
    return redirect('client_delivery_note_list')


# ─── Invoices ───

@login_required
def client_invoice_list(request):
    invoices = ClientInvoice.objects.select_related('client').all()
    return render(request, 'sales/invoice_list.html', {'invoices': invoices})


@login_required
def client_invoice_create_from_note(request, note_pk):
    note = get_object_or_404(ClientDeliveryNote, pk=note_pk)
    if note.status not in ('dispatched', 'delivered'):
        messages.error(request, 'Invoices can only be created from dispatched or delivered notes.')
        return redirect('client_delivery_note_detail', pk=note_pk)

    settings = Settings.load()
    if request.method == 'POST':
        invoice_form = ClientInvoiceForm(request.POST)
        if invoice_form.is_valid():
            invoice = invoice_form.save(commit=False)
            invoice.created_by = request.user
            invoice.client = note.client
            # Calculate totals from lines
            invoice.save()
            invoice.delivery_notes.add(note)

            total = 0
            for line in note.lines.select_related('product'):
                remaining = line.remaining_to_invoice()
                qty_key = f'qty_{line.id}'
                qty = Decimal(request.POST.get(qty_key, remaining))
                if qty > remaining:
                    qty = remaining
                if qty > 0:
                    ClientInvoiceLine.objects.create(
                        invoice=invoice,
                        product=line.product,
                        description=line.description,
                        quantity=qty,
                        unit_of_measure=line.unit_of_measure,
                        unit_price=line.unit_price,
                        discount_amount=line.discount_amount,
                    )
                    total += (qty * line.unit_price) - line.discount_amount
                    line.invoiced_quantity += qty
                    line.save(update_fields=['invoiced_quantity'])

            invoice.subtotal = total
            invoice.tax_amount = total * (invoice.tax_rate / 100)
            invoice.total_amount_due = invoice.subtotal + invoice.tax_amount - invoice.discount_total
            invoice.balance_due = invoice.total_amount_due
            invoice.save()

            note.status = 'invoiced'
            note.save()
            messages.success(request, 'Invoice created successfully.')
            return redirect('client_invoice_detail', pk=invoice.pk)
    else:
        from datetime import timedelta
        invoice_date = timezone.now().date()
        due_date = invoice_date + timedelta(days=note.client.payment_terms_days or settings.default_payment_terms_days)
        invoice_form = ClientInvoiceForm(initial={
            'client': note.client,
            'invoice_date': invoice_date,
            'due_date': due_date,
            'tax_rate': settings.default_tax_rate,
        })

    lines = note.lines.select_related('product').all()
    return render(request, 'sales/invoice_form.html', {
        'form': invoice_form, 'note': note, 'lines': lines,
    })


@login_required
def client_invoice_detail(request, pk):
    invoice = get_object_or_404(ClientInvoice, pk=pk)
    lines = invoice.lines.select_related('product').all()
    payments = invoice.payments.filter(status='applied')
    notes = invoice.delivery_notes.all()
    return render(request, 'sales/invoice_detail.html', {
        'invoice': invoice, 'lines': lines, 'payments': payments, 'delivery_notes': notes,
    })


@login_required
def client_invoice_issue(request, pk):
    invoice = get_object_or_404(ClientInvoice, pk=pk)
    if request.method != 'POST':
        return redirect('client_invoice_detail', pk=pk)
    if invoice.status != 'draft':
        messages.error(request, 'Only draft invoices can be issued.')
        return redirect('client_invoice_detail', pk=pk)
    invoice.status = 'issued'
    invoice.save()
    messages.success(request, 'Invoice issued.')
    return redirect('client_invoice_detail', pk=pk)


@login_required
def client_invoice_cancel(request, pk):
    invoice = get_object_or_404(ClientInvoice, pk=pk)
    if request.method != 'POST':
        return redirect('client_invoice_detail', pk=pk)
    if not request.user.profile.is_administrator():
        messages.error(request, 'Only Administrators can cancel invoices.')
        return redirect('client_invoice_detail', pk=pk)
    if invoice.status == 'paid':
        messages.error(request, 'Paid invoices cannot be cancelled. Issue a credit note instead.')
        return redirect('client_invoice_detail', pk=pk)
    invoice.status = 'cancelled'
    invoice.save()
    messages.success(request, 'Invoice cancelled.')
    return redirect('client_invoice_list')


@login_required
def client_invoice_print(request, pk):
    invoice = get_object_or_404(ClientInvoice, pk=pk)
    company = Settings.load()
    lines = invoice.lines.select_related('product').all()
    notes = invoice.delivery_notes.all()
    return render(request, 'sales/invoice_print.html', {
        'invoice': invoice, 'company': company, 'lines': lines, 'delivery_notes': notes,
    })


# ─── Client Payments ───

@login_required
def client_payment_create(request, invoice_pk):
    invoice = get_object_or_404(ClientInvoice, pk=invoice_pk)
    if request.method == 'POST':
        form = ClientPaymentForm(request.POST, request.FILES)
        if form.is_valid():
            payment = form.save(commit=False)
            payment.invoice = invoice
            payment.created_by = request.user
            payment.status = 'applied'
            payment.save()
            invoice.recalculate_balance()
            messages.success(request, 'Payment recorded successfully.')
            return redirect('client_invoice_detail', pk=invoice.pk)
    else:
        form = ClientPaymentForm()
    return render(request, 'sales/payment_form.html', {'form': form, 'invoice': invoice})


# ─── Sales Receipt Views (Printable) ───

@login_required
def sales_receipt_print(request, pk):
    receipt = get_object_or_404(SalesReceipt, pk=pk)
    company = Settings.load()
    return render(request, 'sales/sales_receipt_print.html', {
        'receipt': receipt, 'company': company,
    })
