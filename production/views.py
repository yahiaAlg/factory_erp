"""
production/views.py

Formula CRUD.
ProductionOrder workflow:
  draft → confirmed (Rule 2: material check)
  confirmed → in_progress
  in_progress → completed (Rule 17: consumption recorded, Rule 25: deviations)
  in_progress → partial completion (§6.3.7)
  any non-completed → cancelled

Rule 15 — only active formulas selectable (form).
Rule 25 — deviation incident report required above tolerance (form).
"""

from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.forms import inlineformset_factory
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

import audit_logs.utils as alog
from core.models import DocumentAttachment, Settings
from core.utils import require_role
from inventory.utils import record_stock_movement
from .forms import (
    FormulaForm,
    FormulaIngredientFormSet,
    ProductionCompletionEntryForm,
    ProductionOrderCompletionForm,
    ProductionOrderConfirmForm,
    ProductionOrderForm,
    ProductionOrderIngredientFormSet,
)
from .models import (
    Formula,
    ProductionCompletionEntry,
    ProductionOrder,
    ProductionOrderIngredient,
)
from .utils import (
    check_production_deviations,
    generate_production_order_number,
    scale_formula_requirements,
)


# ── Formulas ──────────────────────────────────────────────────────────────────


@login_required
@require_role("administrator", "production_manager", "manager")
def formula_list(request):
    qs = Formula.objects.select_related("finished_product")
    status = request.GET.get("status", "")
    q = request.GET.get("q", "").strip()
    if status:
        qs = qs.filter(status=status)
    if q:
        qs = qs.filter(name__icontains=q) | qs.filter(code__icontains=q)
    paginator = Paginator(qs.order_by("name"), 25)
    return render(
        request,
        "production/formula_list.html",
        {
            "page_obj": paginator.get_page(request.GET.get("page")),
            "filters": {"status": status, "q": q},
        },
    )


@login_required
@require_role("administrator", "production_manager", "manager")
def formula_detail(request, pk):
    formula = get_object_or_404(
        Formula.objects.prefetch_related("ingredients__raw_material"), pk=pk
    )
    return render(request, "production/formula_detail.html", {"formula": formula})


@login_required
@require_role("administrator", "production_manager")
def formula_create(request):
    form = FormulaForm(request.POST or None)
    formset = FormulaIngredientFormSet(request.POST or None, prefix="ingredients")
    if form.is_valid() and formset.is_valid():
        with transaction.atomic():
            formula = form.save()
            formset.instance = formula
            formset.save()
        alog.log(
            request,
            "created",
            "production",
            formula.code,
            f"Formula '{formula.name}' created.",
        )
        messages.success(request, f"Formula '{formula.name}' created.")
        return redirect("production:formula_detail", pk=formula.pk)
    return render(
        request,
        "production/formula_form.html",
        {
            "form": form,
            "formset": formset,
            "title": "Create Formula",
        },
    )


@login_required
@require_role("administrator", "production_manager")
def formula_edit(request, pk):
    formula = get_object_or_404(Formula, pk=pk)
    form = FormulaForm(request.POST or None, instance=formula)
    formset = FormulaIngredientFormSet(
        request.POST or None, instance=formula, prefix="ingredients"
    )
    if form.is_valid() and formset.is_valid():
        with transaction.atomic():
            form.save()
            formset.save()
        alog.log(
            request,
            "edited",
            "production",
            formula.code,
            f"Formula '{formula.name}' updated.",
        )
        messages.success(request, "Formula updated.")
        return redirect("production:formula_detail", pk=formula.pk)
    return render(
        request,
        "production/formula_form.html",
        {
            "form": form,
            "formset": formset,
            "title": f"Edit Formula: {formula.name}",
            "formula": formula,
        },
    )


# ── Production Orders ─────────────────────────────────────────────────────────


@login_required
@require_role("administrator", "production_manager", "manager")
def order_list(request):
    qs = ProductionOrder.objects.select_related("product", "formula", "created_by")
    status = request.GET.get("status", "")
    q = request.GET.get("q", "").strip()
    if status:
        qs = qs.filter(status=status)
    if q:
        qs = qs.filter(order_number__icontains=q) | qs.filter(
            product__name__icontains=q
        )
    paginator = Paginator(qs.order_by("-created_at"), 25)
    return render(
        request,
        "production/order_list.html",
        {
            "page_obj": paginator.get_page(request.GET.get("page")),
            "filters": {"status": status, "q": q},
            "STATUS_CHOICES": ProductionOrder.STATUS_CHOICES,
        },
    )


@login_required
@require_role("administrator", "production_manager", "manager")
def order_detail(request, pk):
    order = get_object_or_404(
        ProductionOrder.objects.select_related(
            "product", "formula", "created_by", "completed_by"
        ).prefetch_related(
            "actual_ingredients__raw_material",
            "completion_entries__recorded_by",
        ),
        pk=pk,
    )
    requirements = []
    if order.status == "draft":
        requirements = scale_formula_requirements(order.formula, order.planned_quantity)
    deviations = []
    if order.status in ("in_progress", "completed"):
        deviations = check_production_deviations(order, order.actual_ingredients.all())
    return render(
        request,
        "production/order_detail.html",
        {
            "order": order,
            "requirements": requirements,
            "deviations": deviations,
        },
    )


@login_required
@require_role("administrator", "production_manager")
def order_create(request):
    form = ProductionOrderForm(request.POST or None)
    if form.is_valid():
        with transaction.atomic():
            order = form.save(commit=False)
            order.created_by = request.user
            order.order_number = generate_production_order_number()
            order.status = "draft"
            order.save()
        alog.log(
            request,
            "created",
            "production",
            order.order_number,
            f"Production order {order.order_number} created for {order.product.name}.",
        )
        messages.success(request, f"Order {order.order_number} created.")
        return redirect("production:order_detail", pk=order.pk)
    # Show material availability preview if formula + quantity given
    preview = None
    if form.data.get("formula") and form.data.get("planned_quantity"):
        try:
            from .models import Formula as FM

            formula = FM.objects.get(pk=form.data["formula"])
            qty = Decimal(form.data["planned_quantity"])
            preview = scale_formula_requirements(formula, qty)
        except Exception:
            pass
    return render(
        request,
        "production/order_form.html",
        {
            "form": form,
            "title": "Create Production Order",
            "preview": preview,
        },
    )


@login_required
@require_role("administrator", "production_manager")
def order_confirm(request, pk):
    """
    Draft → Confirmed.
    Rule 2: all materials must be sufficient.
    Populates ProductionOrderIngredient records from formula.
    """
    order = get_object_or_404(ProductionOrder, pk=pk, status="draft")
    confirm_form = ProductionOrderConfirmForm(
        request.POST or None, production_order=order
    )
    requirements = scale_formula_requirements(order.formula, order.planned_quantity)

    if request.method == "POST" and confirm_form.is_valid():
        with transaction.atomic():
            order.status = "confirmed"
            order.save(update_fields=["status"])

            # Pre-populate ingredient consumption records
            if not order.actual_ingredients.exists():
                for req in requirements:
                    ProductionOrderIngredient.objects.create(
                        production_order=order,
                        raw_material_id=req.raw_material_id,
                        planned_quantity=req.planned_quantity,
                        actual_quantity=Decimal("0"),
                    )

        alog.log(
            request,
            "confirmed",
            "production",
            order.order_number,
            f"Production order {order.order_number} confirmed.",
        )
        messages.success(request, f"Order {order.order_number} confirmed.")
        return redirect("production:order_detail", pk=order.pk)

    return render(
        request,
        "production/order_confirm.html",
        {
            "order": order,
            "confirm_form": confirm_form,
            "requirements": requirements,
        },
    )


@login_required
@require_role("administrator", "production_manager")
def order_start(request, pk):
    """Confirmed → In Progress."""
    order = get_object_or_404(ProductionOrder, pk=pk, status="confirmed")
    if request.method == "POST":
        order.status = "in_progress"
        order.save(update_fields=["status"])
        alog.log(
            request,
            "in_progress",
            "production",
            order.order_number,
            f"Production order {order.order_number} started.",
        )
        messages.success(request, f"Order {order.order_number} is now in progress.")
    return redirect("production:order_detail", pk=order.pk)


@login_required
@require_role("administrator", "production_manager")
def order_complete(request, pk):
    """
    In Progress → Completed.
    Rule 17: actual consumption must be recorded on all ingredients.
    Rule 25: deviations above tolerance require incident_report.
    Updates stock: deduct raw materials consumed, add finished product output.
    """
    order = get_object_or_404(ProductionOrder, pk=pk, status="in_progress")
    actual_ingredients = list(
        order.actual_ingredients.select_related("raw_material").all()
    )
    ingredient_formset = ProductionOrderIngredientFormSet(
        request.POST or None, instance=order, prefix="ingredients"
    )
    completion_form = ProductionOrderCompletionForm(
        request.POST or None,
        request.FILES or None,
        instance=order,
        actual_ingredients=actual_ingredients,
        prefix="completion",
    )

    if request.method == "POST":
        formset_valid = ingredient_formset.is_valid()
        completion_valid = completion_form.is_valid()

        if formset_valid and completion_valid:
            # Rule 17: verify all ingredients have actual_quantity > 0
            zero_consumption = [
                f.cleaned_data.get("raw_material")
                for f in ingredient_formset
                if f.cleaned_data.get("actual_quantity", 0) == 0
                and not f.cleaned_data.get("DELETE", False)
            ]
            if zero_consumption:
                messages.error(
                    request,
                    "All ingredient consumption quantities must be recorded before completing the order.",
                )
            else:
                with transaction.atomic():
                    ingredient_formset.save()
                    # Reload after formset save for accurate actual_quantity values
                    fresh_ingredients = list(
                        order.actual_ingredients.select_related("raw_material").all()
                    )

                    order_data = completion_form.save(commit=False)
                    order_data.status = "completed"
                    order_data.completed_by = request.user
                    order_data.save()

                    # Deduct raw materials
                    for ing in fresh_ingredients:
                        record_stock_movement(
                            raw_material=ing.raw_material,
                            movement_type="production_consumption",
                            quantity=-ing.actual_quantity,
                            reference_document=order.order_number,
                            notes=f"Consumed for {order.order_number}",
                            created_by=request.user,
                        )

                    # Add finished product output (good units only)
                    record_stock_movement(
                        finished_product=order.product,
                        movement_type="production_output",
                        quantity=order_data.actual_quantity_produced,
                        reference_document=order.order_number,
                        notes=f"Production output {order.order_number}",
                        created_by=request.user,
                    )

                    # Save incident report as DocumentAttachment if provided
                    incident_file = completion_form.cleaned_data.get("incident_report")
                    if incident_file:
                        from django.contrib.contenttypes.models import ContentType

                        DocumentAttachment.objects.create(
                            content_type=ContentType.objects.get_for_model(order),
                            object_id=order.pk,
                            file=incident_file,
                            filename=incident_file.name,
                            uploaded_by=request.user,
                            description="Production incident/quality report",
                        )
                        alog.log_attachment_uploaded(
                            request,
                            "production",
                            order.order_number,
                            incident_file.name,
                        )

                alog.log(
                    request,
                    "completed",
                    "production",
                    order.order_number,
                    f"Production order {order.order_number} completed. "
                    f"Produced: {order_data.actual_quantity_produced}, "
                    f"Rejected: {order_data.rejected_quantity}.",
                )
                messages.success(request, f"Order {order.order_number} completed.")
                return redirect("production:order_detail", pk=order.pk)

    return render(
        request,
        "production/order_complete.html",
        {
            "order": order,
            "ingredient_formset": ingredient_formset,
            "completion_form": completion_form,
            "actual_ingredients": actual_ingredients,
        },
    )


@login_required
@require_role("administrator", "production_manager")
def order_partial_completion(request, pk):
    """
    §6.3.7 — Record a partial completion without closing the order.
    Adds to actual_quantity_produced; stock is updated incrementally.
    """
    order = get_object_or_404(ProductionOrder, pk=pk, status="in_progress")
    form = ProductionCompletionEntryForm(request.POST or None)

    if form.is_valid():
        with transaction.atomic():
            entry = form.save(commit=False)
            entry.production_order = order
            entry.recorded_by = request.user
            entry.save()

            # Accumulate on the order header
            order.actual_quantity_produced = (
                order.actual_quantity_produced or Decimal("0")
            ) + entry.quantity_produced
            order.rejected_quantity = (
                order.rejected_quantity or Decimal("0")
            ) + entry.rejected_quantity
            order.save(update_fields=["actual_quantity_produced", "rejected_quantity"])

            # Credit finished product stock for the good units
            record_stock_movement(
                finished_product=order.product,
                movement_type="production_output",
                quantity=entry.quantity_produced,
                reference_document=order.order_number,
                notes=f"Partial completion entry #{entry.pk} for {order.order_number}",
                created_by=request.user,
            )

        alog.log_partial_completion(
            request,
            order.order_number,
            entry.quantity_produced,
            entry.rejected_quantity,
        )
        messages.success(
            request,
            f"Partial completion recorded: {entry.quantity_produced} good units.",
        )
        return redirect("production:order_detail", pk=order.pk)

    return render(
        request, "production/order_partial.html", {"order": order, "form": form}
    )


@login_required
@require_role("administrator", "production_manager")
def order_cancel(request, pk):
    """Cancel a non-completed production order."""
    order = get_object_or_404(ProductionOrder, pk=pk)
    if order.status == "completed":
        messages.error(request, "Completed orders cannot be cancelled.")
        return redirect("production:order_detail", pk=pk)
    if request.method == "POST":
        prev = order.status
        order.status = "cancelled"
        order.save(update_fields=["status"])
        alog.log_cancelled(request, "production", order.order_number, prev)
        messages.warning(request, f"Order {order.order_number} cancelled.")
    return redirect("production:order_detail", pk=pk)
