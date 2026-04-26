"""
Production views.
"""

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from decimal import Decimal
from .models import Formula, FormulaIngredient, ProductionOrder, ProductionOrderIngredient, ProductionCompletionEntry
from .forms import FormulaForm, FormulaIngredientForm, ProductionOrderForm
from inventory.models import RawMaterial, FinishedProduct, StockMovement
from core.models import Settings
from audit_logs.models import AuditLog
from core.utils import get_client_ip


# ─── Formula CRUD ───

@login_required
def formula_list(request):
    formulas = Formula.objects.select_related('finished_product').all()
    return render(request, 'production/formula_list.html', {'formulas': formulas})


@login_required
def formula_create(request):
    if request.method == 'POST':
        form = FormulaForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Formula created.')
            return redirect('formula_list')
    else:
        form = FormulaForm()
    return render(request, 'production/formula_form.html', {'form': form})


@login_required
def formula_edit(request, pk):
    formula = get_object_or_404(Formula, pk=pk)
    if request.method == 'POST':
        form = FormulaForm(request.POST, instance=formula)
        if form.is_valid():
            # Archive old version and create new if significantly changed
            # For simplicity, allow edit unless explicitly archived
            form.save()
            messages.success(request, 'Formula updated.')
            return redirect('formula_list')
    else:
        form = FormulaForm(instance=formula)
    ingredients = formula.ingredients.select_related('raw_material').all()
    return render(request, 'production/formula_form.html', {'form': form, 'formula': formula, 'ingredients': ingredients})


@login_required
def formula_add_ingredient(request, pk):
    formula = get_object_or_404(Formula, pk=pk)
    if request.method == 'POST':
        form = FormulaIngredientForm(request.POST)
        if form.is_valid():
            ing = form.save(commit=False)
            ing.formula = formula
            ing.save()
            messages.success(request, 'Ingredient added.')
            return redirect('formula_edit', pk=pk)
    else:
        form = FormulaIngredientForm()
    return render(request, 'production/formula_ingredient_form.html', {'form': form, 'formula': formula})


@login_required
def formula_detail(request, pk):
    formula = get_object_or_404(Formula, pk=pk)
    return render(request, 'production/formula_detail.html', {'formula': formula})


# ─── Production Order CRUD ───

@login_required
def production_order_list(request):
    orders = ProductionOrder.objects.select_related('product', 'formula').all()
    return render(request, 'production/production_order_list.html', {'orders': orders})


@login_required
def production_order_create(request):
    if request.method == 'POST':
        form = ProductionOrderForm(request.POST)
        if form.is_valid():
            order = form.save(commit=False)
            order.status = 'draft'
            order.created_by = request.user
            order.save()
            # Pre-populate planned ingredients from formula
            if order.formula:
                ratio = order.planned_quantity / order.formula.output_quantity if order.formula.output_quantity else 1
                for fi in order.formula.ingredients.select_related('raw_material'):
                    ProductionOrderIngredient.objects.create(
                        production_order=order,
                        raw_material=fi.raw_material,
                        planned_quantity=fi.quantity_required * ratio,
                        actual_quantity=0,
                    )
            messages.success(request, 'Production order created.')
            return redirect('production_order_detail', pk=order.pk)
    else:
        form = ProductionOrderForm()
    return render(request, 'production/production_order_form.html', {'form': form})


@login_required
def production_order_detail(request, pk):
    order = get_object_or_404(ProductionOrder, pk=pk)
    ingredients = order.actual_ingredients.select_related('raw_material').all()
    completions = order.completion_entries.all()
    return render(request, 'production/production_order_detail.html', {
        'order': order, 'ingredients': ingredients, 'completions': completions,
    })


@login_required
def production_order_edit(request, pk):
    order = get_object_or_404(ProductionOrder, pk=pk)
    if order.status not in ('draft', 'confirmed'):
        messages.error(request, 'Only draft or confirmed orders can be edited.')
        return redirect('production_order_detail', pk=pk)
    if request.method == 'POST':
        form = ProductionOrderForm(request.POST, instance=order)
        if form.is_valid():
            form.save()
            messages.success(request, 'Production order updated.')
            return redirect('production_order_detail', pk=pk)
    else:
        form = ProductionOrderForm(instance=order)
    return render(request, 'production/production_order_form.html', {'form': form, 'order': order})


@login_required
def production_order_confirm(request, pk):
    order = get_object_or_404(ProductionOrder, pk=pk)
    if request.method != 'POST':
        return redirect('production_order_detail', pk=pk)
    if order.status != 'draft':
        messages.error(request, 'Only draft orders can be confirmed.')
        return redirect('production_order_detail', pk=pk)

    # Check material availability
    shortages = []
    for ing in order.actual_ingredients.select_related('raw_material'):
        if ing.raw_material.current_stock < ing.planned_quantity:
            shortages.append(f"{ing.raw_material.name}: required {ing.planned_quantity}, available {ing.raw_material.current_stock}")

    if shortages:
        messages.error(request, 'Cannot confirm: material shortages detected: ' + '; '.join(shortages))
        return redirect('production_order_detail', pk=pk)

    with transaction.atomic():
        order.status = 'confirmed'
        order.save()
        # Optional reservation logic: for now we just confirm.

    AuditLog.log_event(
        user=request.user, event_type='confirmed', module='production',
        record_reference=order.order_number,
        action_taken=f'Production order {order.order_number} confirmed',
        ip_address=get_client_ip(request),
    )
    messages.success(request, 'Production order confirmed.')
    return redirect('production_order_detail', pk=pk)


@login_required
def production_order_start(request, pk):
    order = get_object_or_404(ProductionOrder, pk=pk)
    if request.method != 'POST':
        return redirect('production_order_detail', pk=pk)
    if order.status != 'confirmed':
        messages.error(request, 'Only confirmed orders can be started.')
        return redirect('production_order_detail', pk=pk)
    order.status = 'in_progress'
    order.save()
    AuditLog.log_event(
        user=request.user, event_type='in_progress', module='production',
        record_reference=order.order_number,
        action_taken=f'Production order {order.order_number} started',
        ip_address=get_client_ip(request),
    )
    messages.success(request, 'Production order started.')
    return redirect('production_order_detail', pk=pk)


@login_required
def production_order_complete(request, pk):
    order = get_object_or_404(ProductionOrder, pk=pk)
    if request.method != 'POST':
        return redirect('production_order_detail', pk=pk)
    if order.status != 'in_progress':
        messages.error(request, 'Only in-progress orders can be completed.')
        return redirect('production_order_detail', pk=pk)

    settings = Settings.load()
    actual_produced = Decimal(request.POST.get('actual_quantity_produced', 0))
    rejected = Decimal(request.POST.get('rejected_quantity', 0))

    # Validate actual ingredients
    for ing in order.actual_ingredients.select_related('raw_material'):
        actual_key = f'actual_{ing.id}'
        if actual_key in request.POST:
            ing.actual_quantity = Decimal(request.POST.get(actual_key, 0))
            ing.save()

    # Deviation checks
    warnings = []
    requires_proof = False
    for ing in order.actual_ingredients.select_related('raw_material'):
        if ing.planned_quantity > 0:
            over_pct = ((ing.actual_quantity - ing.planned_quantity) / ing.planned_quantity) * 100
            if over_pct > settings.production_overconsumption_tolerance_percent:
                warnings.append(f"Over-consumption of {ing.raw_material.name}: {over_pct:.1f}% above plan")
                requires_proof = True

    if order.planned_quantity > 0:
        good_output = actual_produced
        under_yield_pct = ((order.planned_quantity - good_output) / order.planned_quantity) * 100
        if under_yield_pct > settings.production_underyield_tolerance_percent:
            warnings.append(f"Under-yield: {under_yield_pct:.1f}% below planned")
            requires_proof = True

    if order.planned_quantity > 0:
        reject_pct = (rejected / order.planned_quantity) * 100
        if reject_pct > settings.production_reject_tolerance_percent:
            warnings.append(f"Rejects: {reject_pct:.1f}% of planned output")
            requires_proof = True

    # If proof required, check for attachments
    if requires_proof:
        from core.models import DocumentAttachment
        from django.contrib.contenttypes.models import ContentType
        ct = ContentType.objects.get_for_model(ProductionOrder)
        has_attachments = DocumentAttachment.objects.filter(content_type=ct, object_id=order.pk).exists()
        if not has_attachments:
            messages.error(request, 'Production deviation detected. An incident report / proof document is required before closing. ' + '; '.join(warnings))
            return redirect('production_order_detail', pk=pk)

    with transaction.atomic():
        # Deduct raw material stock
        for ing in order.actual_ingredients.select_related('raw_material'):
            material = ing.raw_material
            material.current_stock -= ing.actual_quantity
            material.save(update_fields=['current_stock'])
            StockMovement.objects.create(
                raw_material=material,
                movement_type='production_consumption',
                quantity=-ing.actual_quantity,
                reference_document=order.order_number,
                balance_after=material.current_stock,
            )

        # Add finished product stock
        good_quantity = actual_produced - rejected
        product = order.product
        product.current_stock += good_quantity
        product.save(update_fields=['current_stock'])
        StockMovement.objects.create(
            finished_product=product,
            movement_type='production_output',
            quantity=good_quantity,
            reference_document=order.order_number,
            balance_after=product.current_stock,
        )

        order.actual_quantity_produced = actual_produced
        order.rejected_quantity = rejected
        order.status = 'completed'
        order.completion_date = timezone.now().date()
        order.completed_by = request.user
        order.save()

    AuditLog.log_event(
        user=request.user, event_type='completed', module='production',
        record_reference=order.order_number,
        action_taken=f'Production order {order.order_number} completed',
        ip_address=get_client_ip(request),
    )
    messages.success(request, 'Production order completed. Stock updated.')
    return redirect('production_order_detail', pk=pk)


@login_required
def production_order_partial_complete(request, pk):
    order = get_object_or_404(ProductionOrder, pk=pk)
    if request.method != 'POST':
        return redirect('production_order_detail', pk=pk)
    if order.status != 'in_progress':
        messages.error(request, 'Only in-progress orders can record partial completion.')
        return redirect('production_order_detail', pk=pk)

    produced = Decimal(request.POST.get('quantity_produced', 0))
    rejected = Decimal(request.POST.get('rejected_quantity', 0))
    notes = request.POST.get('notes', '')

    ProductionCompletionEntry.objects.create(
        production_order=order,
        quantity_produced=produced,
        rejected_quantity=rejected,
        notes=notes,
    )

    with transaction.atomic():
        good = produced - rejected
        product = order.product
        product.current_stock += good
        product.save(update_fields=['current_stock'])
        StockMovement.objects.create(
            finished_product=product,
            movement_type='production_output',
            quantity=good,
            reference_document=order.order_number,
            balance_after=product.current_stock,
        )

    messages.success(request, 'Partial completion recorded.')
    return redirect('production_order_detail', pk=pk)


@login_required
def production_order_cancel(request, pk):
    order = get_object_or_404(ProductionOrder, pk=pk)
    if request.method != 'POST':
        return redirect('production_order_detail', pk=pk)
    if not request.user.profile.is_administrator():
        messages.error(request, 'Only Administrators can cancel production orders.')
        return redirect('production_order_detail', pk=pk)
    if order.status in ('completed', 'cancelled'):
        messages.error(request, 'Completed or already cancelled orders cannot be cancelled.')
        return redirect('production_order_detail', pk=pk)

    order.status = 'cancelled'
    order.save()
    AuditLog.log_event(
        user=request.user, event_type='cancelled', module='production',
        record_reference=order.order_number,
        action_taken=f'Production order {order.order_number} cancelled by Administrator',
        ip_address=get_client_ip(request),
    )
    messages.success(request, 'Production order cancelled.')
    return redirect('production_order_list')


# ─── AJAX: Material Availability ───

@login_required
def material_availability_api(request):
    """Returns JSON with required vs available stock for a formula and planned quantity."""
    formula_id = request.GET.get('formula_id')
    planned_qty = request.GET.get('planned_quantity')
    try:
        formula = Formula.objects.get(pk=formula_id)
        planned_qty = Decimal(planned_qty)
    except Exception:
        return JsonResponse({'error': 'Invalid parameters'}, status=400)

    ratio = planned_qty / formula.output_quantity if formula.output_quantity else 1
    rows = []
    for fi in formula.ingredients.select_related('raw_material'):
        required = fi.quantity_required * ratio
        available = fi.raw_material.current_stock
        rows.append({
            'material_name': fi.raw_material.name,
            'required': str(required),
            'available': str(available),
            'sufficient': available >= required,
            'unit': fi.unit_of_measure,
        })
    return JsonResponse({'rows': rows})
