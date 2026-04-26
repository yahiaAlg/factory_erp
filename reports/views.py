"""
Reports views.
"""

from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from django.db.models import Sum, Q, F, DecimalField
from django.db.models.functions import TruncMonth
from django.utils import timezone
from datetime import datetime
from decimal import Decimal

from inventory.models import RawMaterial, FinishedProduct, StockMovement, StockAdjustment
from suppliers.models import Supplier, SupplierDeliveryNote, SupplierDeliveryNoteLine
from production.models import ProductionOrder, ProductionOrderIngredient
from clients.models import Client
from sales.models import ClientDeliveryNote, ClientDeliveryNoteLine, ClientInvoice, ClientPayment
from expenses.models import ExpenseCategory, Expense
from core.models import Settings


def _date_range(request):
    date_from = request.GET.get('date_from')
    date_to = request.GET.get('date_to')
    if date_from:
        date_from = datetime.strptime(date_from, '%Y-%m-%d').date()
    if date_to:
        date_to = datetime.strptime(date_to, '%Y-%m-%d').date()
    return date_from, date_to


# ─── Stock Reports ───

@login_required
def raw_material_stock_report(request):
    materials = RawMaterial.objects.all()
    category = request.GET.get('category', '')
    if category:
        materials = materials.filter(category=category)
    return render(request, 'reports/raw_material_stock.html', {'materials': materials, 'category': category})


@login_required
def finished_product_stock_report(request):
    products = FinishedProduct.objects.all()
    category = request.GET.get('category', '')
    if category:
        products = products.filter(category=category)
    return render(request, 'reports/finished_product_stock.html', {'products': products, 'category': category})


@login_required
def stock_movement_report(request):
    movements = StockMovement.objects.select_related('raw_material', 'finished_product').all()
    material_id = request.GET.get('material_id')
    product_id = request.GET.get('product_id')
    date_from, date_to = _date_range(request)
    if material_id:
        movements = movements.filter(raw_material_id=material_id)
    if product_id:
        movements = movements.filter(finished_product_id=product_id)
    if date_from:
        movements = movements.filter(created_at__date__gte=date_from)
    if date_to:
        movements = movements.filter(created_at__date__lte=date_to)
    return render(request, 'reports/stock_movement.html', {'movements': movements})


@login_required
def low_stock_alert_report(request):
    raw = RawMaterial.objects.filter(current_stock__lte=F('minimum_stock_level'))
    finished = FinishedProduct.objects.filter(current_stock__lte=F('minimum_stock_level'))
    return render(request, 'reports/low_stock.html', {'raw_materials': raw, 'finished_products': finished})


# ─── Purchasing Reports ───

@login_required
def supplier_delivery_summary(request):
    date_from, date_to = _date_range(request)
    notes = SupplierDeliveryNote.objects.filter(status='validated')
    if date_from:
        notes = notes.filter(delivery_date__gte=date_from)
    if date_to:
        notes = notes.filter(delivery_date__lte=date_to)
    supplier_id = request.GET.get('supplier_id')
    if supplier_id:
        notes = notes.filter(supplier_id=supplier_id)
    summary = notes.values('supplier__name').annotate(total_value=Sum('total_value'))
    return render(request, 'reports/supplier_delivery_summary.html', {
        'notes': notes, 'summary': summary,
    })


@login_required
def raw_material_received_report(request):
    date_from, date_to = _date_range(request)
    lines = SupplierDeliveryNoteLine.objects.select_related('raw_material', 'delivery_note__supplier')
    lines = lines.filter(delivery_note__status='validated')
    material_id = request.GET.get('material_id')
    if material_id:
        lines = lines.filter(raw_material_id=material_id)
    if date_from:
        lines = lines.filter(delivery_note__delivery_date__gte=date_from)
    if date_to:
        lines = lines.filter(delivery_note__delivery_date__lte=date_to)
    return render(request, 'reports/raw_material_received.html', {'lines': lines})


# ─── Production Reports ───

@login_required
def production_order_summary(request):
    date_from, date_to = _date_range(request)
    orders = ProductionOrder.objects.select_related('product', 'formula')
    if date_from:
        orders = orders.filter(planned_start_date__gte=date_from)
    if date_to:
        orders = orders.filter(planned_start_date__lte=date_to)
    return render(request, 'reports/production_order_summary.html', {'orders': orders})


@login_required
def production_efficiency_report(request):
    date_from, date_to = _date_range(request)
    ingredients = ProductionOrderIngredient.objects.select_related('production_order', 'raw_material')
    ingredients = ingredients.filter(production_order__status='completed')
    if date_from:
        ingredients = ingredients.filter(production_order__completion_date__gte=date_from)
    if date_to:
        ingredients = ingredients.filter(production_order__completion_date__lte=date_to)
    return render(request, 'reports/production_efficiency.html', {'ingredients': ingredients})


@login_required
def waste_rejects_report(request):
    date_from, date_to = _date_range(request)
    orders = ProductionOrder.objects.filter(status='completed', rejected_quantity__gt=0)
    if date_from:
        orders = orders.filter(completion_date__gte=date_from)
    if date_to:
        orders = orders.filter(completion_date__lte=date_to)
    return render(request, 'reports/waste_rejects.html', {'orders': orders})


@login_required
def raw_material_consumption_report(request):
    date_from, date_to = _date_range(request)
    ingredients = ProductionOrderIngredient.objects.filter(
        production_order__status='completed'
    ).values('raw_material__name').annotate(total_consumed=Sum('actual_quantity'))
    if date_from:
        ingredients = ingredients.filter(production_order__completion_date__gte=date_from)
    if date_to:
        ingredients = ingredients.filter(production_order__completion_date__lte=date_to)
    return render(request, 'reports/raw_material_consumption.html', {'ingredients': ingredients})


# ─── Sales Reports ───

@login_required
def sales_by_client_report(request):
    date_from, date_to = _date_range(request)
    lines = ClientDeliveryNoteLine.objects.select_related('delivery_note__client')
    lines = lines.filter(delivery_note__status__in=['dispatched', 'delivered', 'invoiced'])
    if date_from:
        lines = lines.filter(delivery_note__delivery_date__gte=date_from)
    if date_to:
        lines = lines.filter(delivery_note__delivery_date__lte=date_to)
    summary = lines.values('delivery_note__client__name').annotate(
        total_quantity=Sum('quantity'),
        total_value=Sum('total_line_value')
    )
    return render(request, 'reports/sales_by_client.html', {'summary': summary})


@login_required
def sales_by_product_report(request):
    date_from, date_to = _date_range(request)
    lines = ClientDeliveryNoteLine.objects.select_related('product')
    lines = lines.filter(delivery_note__status__in=['dispatched', 'delivered', 'invoiced'])
    if date_from:
        lines = lines.filter(delivery_note__delivery_date__gte=date_from)
    if date_to:
        lines = lines.filter(delivery_note__delivery_date__lte=date_to)
    summary = lines.values('product__name').annotate(
        total_quantity=Sum('quantity'),
        total_value=Sum('total_line_value')
    )
    return render(request, 'reports/sales_by_product.html', {'summary': summary})


@login_required
def delivery_note_status_report(request):
    notes = ClientDeliveryNote.objects.select_related('client').all()
    status = request.GET.get('status')
    if status:
        notes = notes.filter(status=status)
    return render(request, 'reports/delivery_note_status.html', {'notes': notes})


# ─── Invoice & Financial Reports ───

@login_required
def invoice_ageing_report(request):
    today = timezone.now().date()
    invoices = ClientInvoice.objects.filter(status__in=['issued', 'partially_paid'])
    buckets = {
        'current': [],
        '1_30': [],
        '31_60': [],
        '60_plus': [],
    }
    from datetime import timedelta
    for inv in invoices:
        overdue = (today - inv.due_date).days
        if overdue <= 0:
            buckets['current'].append(inv)
        elif overdue <= 30:
            buckets['1_30'].append(inv)
        elif overdue <= 60:
            buckets['31_60'].append(inv)
        else:
            buckets['60_plus'].append(inv)
    return render(request, 'reports/invoice_ageing.html', {'buckets': buckets})


@login_required
def invoice_summary_report(request):
    date_from, date_to = _date_range(request)
    invoices = ClientInvoice.objects.select_related('client')
    if date_from:
        invoices = invoices.filter(invoice_date__gte=date_from)
    if date_to:
        invoices = invoices.filter(invoice_date__lte=date_to)
    status = request.GET.get('status')
    if status:
        invoices = invoices.filter(status=status)
    return render(request, 'reports/invoice_summary.html', {'invoices': invoices})


@login_required
def revenue_report(request):
    date_from, date_to = _date_range(request)
    invoices = ClientInvoice.objects.filter(status__in=['issued', 'partially_paid', 'paid'])
    if date_from:
        invoices = invoices.filter(invoice_date__gte=date_from)
    if date_to:
        invoices = invoices.filter(invoice_date__lte=date_to)
    monthly = invoices.annotate(month=TruncMonth('invoice_date')).values('month').annotate(
        total=Sum('total_amount_due')
    ).order_by('month')
    return render(request, 'reports/revenue.html', {'monthly': monthly})


@login_required
def payment_received_report(request):
    date_from, date_to = _date_range(request)
    payments = ClientPayment.objects.select_related('invoice__client')
    payments = payments.filter(status='applied')
    if date_from:
        payments = payments.filter(payment_date__gte=date_from)
    if date_to:
        payments = payments.filter(payment_date__lte=date_to)
    return render(request, 'reports/payment_received.html', {'payments': payments})


# ─── Expense Reports ───

@login_required
def expense_summary_by_category(request):
    date_from, date_to = _date_range(request)
    expenses = Expense.objects.filter(status='validated')
    if date_from:
        expenses = expenses.filter(expense_date__gte=date_from)
    if date_to:
        expenses = expenses.filter(expense_date__lte=date_to)
    summary = expenses.values('category__name').annotate(total=Sum('amount'))
    return render(request, 'reports/expense_summary.html', {'summary': summary})


@login_required
def expense_detail_report(request):
    date_from, date_to = _date_range(request)
    expenses = Expense.objects.select_related('category').filter(status='validated')
    if date_from:
        expenses = expenses.filter(expense_date__gte=date_from)
    if date_to:
        expenses = expenses.filter(expense_date__lte=date_to)
    return render(request, 'reports/expense_detail.html', {'expenses': expenses})


@login_required
def monthly_expense_trend(request):
    year = request.GET.get('year', timezone.now().year)
    try:
        year = int(year)
    except Exception:
        year = timezone.now().year
    expenses = Expense.objects.filter(
        status='validated', expense_date__year=year
    ).annotate(month=TruncMonth('expense_date')).values('month').annotate(
        total=Sum('amount')
    ).order_by('month')
    return render(request, 'reports/monthly_expense_trend.html', {'expenses': expenses, 'year': year})


# ─── Profitability Overview ───

@login_required
def profitability_overview(request):
    date_from, date_to = _date_range(request)
    invoices = ClientInvoice.objects.filter(status__in=['issued', 'partially_paid', 'paid'])
    expenses = Expense.objects.filter(status='validated')
    production = ProductionOrderIngredient.objects.filter(production_order__status='completed')

    if date_from:
        invoices = invoices.filter(invoice_date__gte=date_from)
        expenses = expenses.filter(expense_date__gte=date_from)
        production = production.filter(production_order__completion_date__gte=date_from)
    if date_to:
        invoices = invoices.filter(invoice_date__lte=date_to)
        expenses = expenses.filter(expense_date__lte=date_to)
        production = production.filter(production_order__completion_date__lte=date_to)

    total_revenue = invoices.aggregate(total=Sum('total_amount_due'))['total'] or Decimal('0')
    total_expenses = expenses.aggregate(total=Sum('amount'))['total'] or Decimal('0')

    # Cost of raw materials consumed: actual_quantity * unit_price from delivery notes (simplified)
    # Using average unit price from latest delivery note per material as approximation
    raw_material_cost = Decimal('0')
    for ing in production:
        # simplistic: use last unit price from supplier delivery note
        last_line = ing.raw_material.supplier_delivery_lines.order_by('-delivery_note__delivery_date').first()
        unit_cost = last_line.unit_price if last_line else Decimal('0')
        raw_material_cost += ing.actual_quantity * unit_cost

    gross_profit = total_revenue - raw_material_cost
    net_result = gross_profit - total_expenses

    return render(request, 'reports/profitability.html', {
        'total_revenue': total_revenue,
        'raw_material_cost': raw_material_cost,
        'gross_profit': gross_profit,
        'total_expenses': total_expenses,
        'net_result': net_result,
    })
