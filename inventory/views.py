"""
Inventory views.
"""

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.utils import timezone
from django.http import JsonResponse
from .models import RawMaterial, FinishedProduct, StockAdjustment, StockMovement
from .forms import RawMaterialForm, FinishedProductForm, StockAdjustmentForm
from core.models import Settings
from audit_logs.models import AuditLog
from core.utils import get_client_ip


# ─── Raw Materials ───

@login_required
def raw_material_list(request):
    materials = RawMaterial.objects.all()
    return render(request, 'inventory/raw_material_list.html', {'materials': materials})


@login_required
def raw_material_create(request):
    if request.method == 'POST':
        form = RawMaterialForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Raw material created.')
            return redirect('raw_material_list')
    else:
        form = RawMaterialForm()
    return render(request, 'inventory/raw_material_form.html', {'form': form})


@login_required
def raw_material_edit(request, pk):
    material = get_object_or_404(RawMaterial, pk=pk)
    if request.method == 'POST':
        form = RawMaterialForm(request.POST, instance=material)
        if form.is_valid():
            form.save()
            messages.success(request, 'Raw material updated.')
            return redirect('raw_material_list')
    else:
        form = RawMaterialForm(instance=material)
    return render(request, 'inventory/raw_material_form.html', {'form': form, 'material': material})


# ─── Finished Products ───

@login_required
def finished_product_list(request):
    products = FinishedProduct.objects.all()
    return render(request, 'inventory/finished_product_list.html', {'products': products})


@login_required
def finished_product_create(request):
    if request.method == 'POST':
        form = FinishedProductForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Finished product created.')
            return redirect('finished_product_list')
    else:
        form = FinishedProductForm()
    return render(request, 'inventory/finished_product_form.html', {'form': form})


@login_required
def finished_product_edit(request, pk):
    product = get_object_or_404(FinishedProduct, pk=pk)
    if request.method == 'POST':
        form = FinishedProductForm(request.POST, instance=product)
        if form.is_valid():
            form.save()
            messages.success(request, 'Finished product updated.')
            return redirect('finished_product_list')
    else:
        form = FinishedProductForm(instance=product)
    return render(request, 'inventory/finished_product_form.html', {'form': form, 'product': product})


# ─── Stock Adjustments ───

@login_required
def stock_adjustment_list(request):
    adjustments = StockAdjustment.objects.select_related('raw_material', 'finished_product', 'created_by').all()
    return render(request, 'inventory/stock_adjustment_list.html', {'adjustments': adjustments})


@login_required
def stock_adjustment_create(request):
    settings = Settings.load()
    if request.method == 'POST':
        form = StockAdjustmentForm(request.POST, request.FILES)
        if form.is_valid():
            adjustment = form.save(commit=False)
            adjustment.created_by = request.user

            if not adjustment.proof_document:
                messages.error(request, 'A proof document is mandatory for all stock adjustments.')
                return render(request, 'inventory/stock_adjustment_form.html', {'form': form})

            if adjustment.quantity <= settings.stock_adjustment_threshold:
                adjustment.status = 'auto_validated'
                adjustment.approved_by = request.user
                adjustment.approved_at = timezone.now()
                _apply_adjustment(adjustment)
                messages.success(request, 'Stock adjustment auto-validated and applied.')
            else:
                adjustment.status = 'draft'
                messages.success(request, 'Stock adjustment submitted for Administrator approval.')

            adjustment.save()
            AuditLog.log_event(
                user=request.user, event_type='stock_adjustment_created', module='inventory',
                record_reference=f'ADJ-{adjustment.id}',
                action_taken=str(adjustment),
                ip_address=get_client_ip(request),
            )
            return redirect('stock_adjustment_list')
    else:
        form = StockAdjustmentForm()
    return render(request, 'inventory/stock_adjustment_form.html', {'form': form})


@login_required
def stock_adjustment_approve(request, pk):
    adjustment = get_object_or_404(StockAdjustment, pk=pk)
    if request.method != 'POST':
        return redirect('stock_adjustment_list')
    if not request.user.profile.is_administrator():
        messages.error(request, 'Only Administrators can approve adjustments.')
        return redirect('stock_adjustment_list')
    if adjustment.status != 'draft':
        messages.error(request, 'Only draft adjustments can be approved.')
        return redirect('stock_adjustment_list')

    with transaction.atomic():
        adjustment.status = 'approved'
        adjustment.approved_by = request.user
        adjustment.approved_at = timezone.now()
        adjustment.save()
        _apply_adjustment(adjustment)

    AuditLog.log_event(
        user=request.user, event_type='stock_adjustment_approved', module='inventory',
        record_reference=f'ADJ-{adjustment.id}',
        action_taken=f'Stock adjustment {adjustment.id} approved',
        ip_address=get_client_ip(request),
    )
    messages.success(request, 'Stock adjustment approved and applied.')
    return redirect('stock_adjustment_list')


@login_required
def stock_adjustment_reject(request, pk):
    adjustment = get_object_or_404(StockAdjustment, pk=pk)
    if request.method != 'POST':
        return redirect('stock_adjustment_list')
    if not request.user.profile.is_administrator():
        messages.error(request, 'Only Administrators can reject adjustments.')
        return redirect('stock_adjustment_list')
    if adjustment.status != 'draft':
        messages.error(request, 'Only draft adjustments can be rejected.')
        return redirect('stock_adjustment_list')
    adjustment.status = 'rejected'
    adjustment.approved_by = request.user
    adjustment.approved_at = timezone.now()
    adjustment.save()
    AuditLog.log_event(
        user=request.user, event_type='stock_adjustment_rejected', module='inventory',
        record_reference=f'ADJ-{adjustment.id}',
        action_taken=f'Stock adjustment {adjustment.id} rejected',
        ip_address=get_client_ip(request),
    )
    messages.success(request, 'Stock adjustment rejected.')
    return redirect('stock_adjustment_list')


# ─── Stock Movements ───

@login_required
def stock_movement_list(request):
    movements = StockMovement.objects.select_related('raw_material', 'finished_product').all()
    return render(request, 'inventory/stock_movement_list.html', {'movements': movements})


@login_required
def stock_movement_detail_raw(request, pk):
    material = get_object_or_404(RawMaterial, pk=pk)
    movements = StockMovement.objects.filter(raw_material=material).order_by('-created_at')
    return render(request, 'inventory/stock_movement_detail.html', {'target': material, 'movements': movements})


@login_required
def stock_movement_detail_finished(request, pk):
    product = get_object_or_404(FinishedProduct, pk=pk)
    movements = StockMovement.objects.filter(finished_product=product).order_by('-created_at')
    return render(request, 'inventory/stock_movement_detail.html', {'target': product, 'movements': movements})


# ─── Helpers ───

def _apply_adjustment(adjustment):
    if adjustment.target_type == 'raw_material' and adjustment.raw_material:
        material = adjustment.raw_material
        if adjustment.adjustment_type == 'increase':
            material.current_stock += adjustment.quantity
        else:
            material.current_stock -= adjustment.quantity
        material.save(update_fields=['current_stock'])
        StockMovement.objects.create(
            raw_material=material,
            movement_type='adjustment',
            quantity=adjustment.quantity if adjustment.adjustment_type == 'increase' else -adjustment.quantity,
            reference_document=f'ADJ-{adjustment.id}',
            balance_after=material.current_stock,
        )
    elif adjustment.target_type == 'finished_product' and adjustment.finished_product:
        product = adjustment.finished_product
        if adjustment.adjustment_type == 'increase':
            product.current_stock += adjustment.quantity
        else:
            product.current_stock -= adjustment.quantity
        product.save(update_fields=['current_stock'])
        StockMovement.objects.create(
            finished_product=product,
            movement_type='adjustment',
            quantity=adjustment.quantity if adjustment.adjustment_type == 'increase' else -adjustment.quantity,
            reference_document=f'ADJ-{adjustment.id}',
            balance_after=product.current_stock,
        )
