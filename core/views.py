"""
Core views for login, logout, dashboard, company info, and settings.
"""

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.db import models
from .models import CompanyInformation, Settings, Profile
from .forms import CompanyInformationForm, SettingsForm, UserCreateForm, ProfileForm
from inventory.models import RawMaterial, FinishedProduct
from production.models import ProductionOrder
from suppliers.models import SupplierDeliveryNote
from sales.models import ClientInvoice
from expenses.models import Expense
from audit_logs.models import AuditLog
from django.contrib.auth.models import User
from .utils import get_client_ip


def user_login(request):
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            AuditLog.log_event(
                user=user, event_type='login', module='core',
                record_reference=f'User:{user.username}',
                action_taken='User logged in',
                ip_address=get_client_ip(request),
            )
            return redirect('dashboard')
        else:
            messages.error(request, 'Invalid username or password.')
            return redirect('login')
    return render(request, 'core/login.html')


def user_logout(request):
    if request.user.is_authenticated:
        AuditLog.log_event(
            user=request.user, event_type='logout', module='core',
            record_reference=f'User:{request.user.username}',
            action_taken='User logged out',
            ip_address=get_client_ip(request),
        )
    logout(request)
    return redirect('login')


@login_required
def dashboard(request):
    """Management overview dashboard."""
    if not hasattr(request.user, 'profile'):
        messages.error(request, 'User profile not found.')
        return redirect('login')

    low_raw = RawMaterial.objects.filter(current_stock__lte=models.F('minimum_stock_level'))
    low_finished = FinishedProduct.objects.filter(current_stock__lte=models.F('minimum_stock_level'))
    prod_in_progress = ProductionOrder.objects.filter(status='in_progress')
    pending_supplier_dn = SupplierDeliveryNote.objects.filter(status='draft')
    outstanding_invoices = ClientInvoice.objects.filter(status__in=['issued', 'partially_paid'])

    total_sales_this_month = 0
    total_expenses_this_month = 0

    from django.utils import timezone
    import calendar
    now = timezone.now()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    # Simple aggregations
    from django.db.models import Sum
    sales_agg = ClientInvoice.objects.filter(
        invoice_date__gte=month_start, status__in=['issued', 'partially_paid', 'paid']
    ).aggregate(total=Sum('total_amount_due'))
    total_sales_this_month = sales_agg.get('total') or 0

    expenses_agg = Expense.objects.filter(
        expense_date__gte=month_start, status='validated'
    ).aggregate(total=Sum('amount'))
    total_expenses_this_month = expenses_agg.get('total') or 0

    # Audit activity feed (last 48h) for administrators
    audit_feed = []
    if request.user.profile.is_administrator():
        from django.utils import timezone
        from datetime import timedelta
        cutoff = timezone.now() - timedelta(hours=48)
        audit_feed = AuditLog.objects.filter(timestamp__gte=cutoff).order_by('-timestamp')[:50]

    context = {
        'low_raw_materials': low_raw,
        'low_finished_products': low_finished,
        'production_orders_in_progress': prod_in_progress,
        'pending_supplier_delivery_notes': pending_supplier_dn,
        'outstanding_invoices': outstanding_invoices,
        'total_sales_this_month': total_sales_this_month,
        'total_expenses_this_month': total_expenses_this_month,
        'audit_feed': audit_feed,
    }
    return render(request, 'core/dashboard.html', context)


@login_required
def company_information_edit(request):
    if not request.user.profile.is_administrator():
        messages.error(request, 'You do not have permission to access this page.')
        return redirect('dashboard')
    company = CompanyInformation.load()
    if request.method == 'POST':
        form = CompanyInformationForm(request.POST, request.FILES, instance=company)
        if form.is_valid():
            form.save()
            messages.success(request, 'Company information updated successfully.')
            return redirect('company_information')
    else:
        form = CompanyInformationForm(instance=company)
    return render(request, 'core/company_information.html', {'form': form})


@login_required
def system_settings(request):
    if not request.user.profile.is_administrator():
        messages.error(request, 'You do not have permission to access this page.')
        return redirect('dashboard')
    settings_obj = Settings.load()
    if request.method == 'POST':
        form = SettingsForm(request.POST, instance=settings_obj)
        if form.is_valid():
            form.save()
            messages.success(request, 'Settings updated successfully.')
            return redirect('system_settings')
    else:
        form = SettingsForm(instance=settings_obj)
    return render(request, 'core/settings.html', {'form': form})


@login_required
def user_list(request):
    if not request.user.profile.is_administrator():
        messages.error(request, 'Permission denied.')
        return redirect('dashboard')
    users = User.objects.select_related('profile').all()
    return render(request, 'core/user_list.html', {'users': users})


@login_required
def user_create(request):
    if not request.user.profile.is_administrator():
        messages.error(request, 'Permission denied.')
        return redirect('dashboard')
    if request.method == 'POST':
        form = UserCreateForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'User created successfully.')
            return redirect('user_list')
    else:
        form = UserCreateForm()
    return render(request, 'core/user_form.html', {'form': form})


@login_required
def user_edit(request, user_id):
    if not request.user.profile.is_administrator():
        messages.error(request, 'Permission denied.')
        return redirect('dashboard')
    user_obj = get_object_or_404(User, pk=user_id)
    profile = user_obj.profile
    if request.method == 'POST':
        form = ProfileForm(request.POST, instance=profile)
        if form.is_valid():
            form.save()
            messages.success(request, 'User profile updated.')
            return redirect('user_list')
    else:
        form = ProfileForm(instance=profile)
    return render(request, 'core/user_form.html', {'form': form, 'edit_user': user_obj})


@login_required
def audit_dashboard(request):
    """Administrator Audit & Oversight Dashboard."""
    if not request.user.profile.is_administrator():
        messages.error(request, 'Permission denied.')
        return redirect('dashboard')

    from django.utils import timezone
    from datetime import timedelta
    cutoff = timezone.now() - timedelta(hours=48)
    recent_activity = AuditLog.objects.filter(timestamp__gte=cutoff).order_by('-timestamp')

    today = timezone.now().date()
    month_start = today.replace(day=1)

    sensitive_summary = {
        'stock_adjustments_submitted': AuditLog.objects.filter(
            event_type='stock_adjustment_created', timestamp__date=today
        ).count(),
        'unproven_validations': AuditLog.objects.filter(
            event_type__in=['validated_without_proof', 'unproven_validation'],
            timestamp__date__gte=month_start
        ).count(),
        'admin_overrides': AuditLog.objects.filter(
            event_type='admin_override', timestamp__date__gte=month_start
        ).count(),
        'cancelled_documents': AuditLog.objects.filter(
            event_type='cancelled', timestamp__date__gte=month_start
        ).count(),
    }

    from inventory.models import StockAdjustment
    from expenses.models import Expense
    pending_adjustments = StockAdjustment.objects.filter(status='draft')
    pending_expenses = Expense.objects.filter(status='draft')

    context = {
        'recent_activity': recent_activity,
        'sensitive_summary': sensitive_summary,
        'pending_adjustments': pending_adjustments,
        'pending_expenses': pending_expenses,
    }
    return render(request, 'core/audit_dashboard.html', context)


@login_required
def low_stock_api(request):
    """JSON endpoint for low stock alerts (minimal AJAX as required)."""
    low_raw = list(RawMaterial.objects.filter(
        current_stock__lte=models.F('minimum_stock_level')
    ).values('material_code', 'material_name', 'current_stock', 'minimum_stock_level'))
    low_fp = list(FinishedProduct.objects.filter(
        current_stock__lte=models.F('minimum_stock_level')
    ).values('product_code', 'product_name', 'current_stock', 'minimum_stock_level'))
    return JsonResponse({'raw_materials': low_raw, 'finished_products': low_fp})
