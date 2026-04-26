"""
inventory/views.py

Raw Materials, Finished Products: CRUD.
Stock Adjustments: create → (draft | auto_validated) → approve/reject.

Rules enforced:
  Rule 3  — reason mandatory (form)
  Rule 4  — above-threshold → draft; below → auto_validated
  Rule 24 — proof document required (form)
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

import audit_logs.utils as alog
from core.utils import require_role
from .forms import FinishedProductForm, RawMaterialForm, StockAdjustmentForm
from .models import FinishedProduct, RawMaterial, StockAdjustment, StockMovement
from .utils import (
    low_stock_finished_products,
    low_stock_raw_materials,
    record_stock_movement,
)


# ── Raw Materials ─────────────────────────────────────────────────────────────


@login_required
@require_role("administrator", "storekeeper", "production_manager", "manager")
def raw_material_list(request):
    qs = RawMaterial.objects.all()
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    low_stock = request.GET.get("low_stock", "")
    if q:
        qs = qs.filter(name__icontains=q) | qs.filter(code__icontains=q)
    if status in ("active", "inactive"):
        qs = qs.filter(status=status)
    if low_stock:
        from django.db.models import F

        qs = qs.filter(current_stock__lte=F("minimum_stock_level"))
    paginator = Paginator(qs.order_by("name"), 25)
    return render(
        request,
        "inventory/raw_material_list.html",
        {
            "page_obj": paginator.get_page(request.GET.get("page")),
            "filters": {"q": q, "status": status, "low_stock": low_stock},
            "low_stock_items": low_stock_raw_materials().count(),
        },
    )


@login_required
@require_role("administrator", "storekeeper", "production_manager", "manager")
def raw_material_detail(request, pk):
    mat = get_object_or_404(RawMaterial, pk=pk)
    movements = mat.movements.select_related("created_by").order_by("-created_at")[:20]
    return render(
        request,
        "inventory/raw_material_detail.html",
        {"material": mat, "movements": movements},
    )


@login_required
@require_role("administrator", "storekeeper")
def raw_material_create(request):
    form = RawMaterialForm(request.POST or None)
    if form.is_valid():
        mat = form.save()
        alog.log(
            request,
            "created",
            "inventory",
            mat.code,
            f"Raw material '{mat.name}' created.",
        )
        messages.success(request, f"'{mat.name}' created.")
        return redirect("inventory:raw_material_detail", pk=mat.pk)
    return render(
        request,
        "inventory/raw_material_form.html",
        {"form": form, "title": "Add Raw Material"},
    )


@login_required
@require_role("administrator", "storekeeper")
def raw_material_edit(request, pk):
    mat = get_object_or_404(RawMaterial, pk=pk)
    form = RawMaterialForm(request.POST or None, instance=mat)
    if form.is_valid():
        form.save()
        alog.log(
            request,
            "edited",
            "inventory",
            mat.code,
            f"Raw material '{mat.name}' updated.",
        )
        messages.success(request, "Updated.")
        return redirect("inventory:raw_material_detail", pk=mat.pk)
    return render(
        request,
        "inventory/raw_material_form.html",
        {"form": form, "title": f"Edit {mat.name}", "material": mat},
    )


# ── Finished Products ─────────────────────────────────────────────────────────


@login_required
@require_role(
    "administrator", "storekeeper", "production_manager", "sales_staff", "manager"
)
def finished_product_list(request):
    qs = FinishedProduct.objects.all()
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    low_stock = request.GET.get("low_stock", "")
    if q:
        qs = qs.filter(name__icontains=q) | qs.filter(code__icontains=q)
    if status:
        qs = qs.filter(status=status)
    if low_stock:
        from django.db.models import F

        qs = qs.filter(current_stock__lte=F("minimum_stock_level"))
    paginator = Paginator(qs.order_by("name"), 25)
    return render(
        request,
        "inventory/finished_product_list.html",
        {
            "page_obj": paginator.get_page(request.GET.get("page")),
            "filters": {"q": q, "status": status, "low_stock": low_stock},
        },
    )


@login_required
@require_role(
    "administrator", "storekeeper", "production_manager", "sales_staff", "manager"
)
def finished_product_detail(request, pk):
    product = get_object_or_404(FinishedProduct, pk=pk)
    movements = product.movements.select_related("created_by").order_by("-created_at")[
        :20
    ]
    return render(
        request,
        "inventory/finished_product_detail.html",
        {
            "product": product,
            "movements": movements,
        },
    )


@login_required
@require_role("administrator", "storekeeper")
def finished_product_create(request):
    form = FinishedProductForm(request.POST or None)
    if form.is_valid():
        product = form.save()
        alog.log(
            request,
            "created",
            "inventory",
            product.code,
            f"Finished product '{product.name}' created.",
        )
        messages.success(request, f"'{product.name}' created.")
        return redirect("inventory:finished_product_detail", pk=product.pk)
    return render(
        request,
        "inventory/finished_product_form.html",
        {"form": form, "title": "Add Finished Product"},
    )


@login_required
@require_role("administrator", "storekeeper")
def finished_product_edit(request, pk):
    product = get_object_or_404(FinishedProduct, pk=pk)
    form = FinishedProductForm(request.POST or None, instance=product)
    if form.is_valid():
        form.save()
        alog.log(
            request,
            "edited",
            "inventory",
            product.code,
            f"Finished product '{product.name}' updated.",
        )
        messages.success(request, "Updated.")
        return redirect("inventory:finished_product_detail", pk=product.pk)
    return render(
        request,
        "inventory/finished_product_form.html",
        {
            "form": form,
            "title": f"Edit {product.name}",
            "product": product,
        },
    )


# ── Stock Adjustments ─────────────────────────────────────────────────────────


@login_required
@require_role("administrator", "storekeeper", "manager")
def adjustment_list(request):
    qs = StockAdjustment.objects.select_related(
        "raw_material", "finished_product", "created_by", "approved_by"
    )
    status = request.GET.get("status", "")
    if status:
        qs = qs.filter(status=status)
    paginator = Paginator(qs.order_by("-created_at"), 25)
    return render(
        request,
        "inventory/adjustment_list.html",
        {
            "page_obj": paginator.get_page(request.GET.get("page")),
            "filters": {"status": status},
            "STATUS_CHOICES": StockAdjustment.STATUS_CHOICES,
        },
    )


@login_required
@require_role("administrator", "storekeeper")
def adjustment_create(request):
    """
    Rule 3  — reason mandatory (enforced in form).
    Rule 4  — auto-validate if qty ≤ threshold; else keep draft.
    Rule 24 — proof doc required (enforced in form).
    """
    from core.models import Settings

    form = StockAdjustmentForm(request.POST or None, request.FILES or None)
    if form.is_valid():
        adj = form.save(commit=False)
        adj.created_by = request.user

        settings = Settings.load()
        requires_approval = form.requires_approval

        if requires_approval:
            adj.status = "draft"
        else:
            adj.status = "auto_validated"

        with transaction.atomic():
            adj.save()

            # If auto-validated, immediately apply the stock change
            if adj.status == "auto_validated":
                _apply_adjustment(adj, request.user)

        proof_present = bool(adj.proof_document)
        alog.log_stock_adjustment_created(
            request,
            str(adj.pk),
            f"Stock adjustment #{adj.pk} ({adj.adjustment_type} {adj.quantity}) created. "
            f"Status: {adj.status}.",
            proof_present,
        )
        messages.success(
            request,
            (
                "Adjustment created and applied automatically."
                if adj.status == "auto_validated"
                else "Adjustment submitted for Administrator approval."
            ),
        )
        return redirect("inventory:adjustment_detail", pk=adj.pk)

    return render(
        request,
        "inventory/adjustment_form.html",
        {"form": form, "title": "New Stock Adjustment"},
    )


@login_required
@require_role("administrator", "storekeeper", "manager")
def adjustment_detail(request, pk):
    adj = get_object_or_404(
        StockAdjustment.objects.select_related(
            "raw_material", "finished_product", "created_by", "approved_by"
        ),
        pk=pk,
    )
    return render(request, "inventory/adjustment_detail.html", {"adjustment": adj})


@login_required
@require_role("administrator")
def adjustment_approve(request, pk):
    """Rule 4 — Administrator approves above-threshold adjustment and applies it."""
    adj = get_object_or_404(StockAdjustment, pk=pk, status="draft")
    if request.method == "POST":
        with transaction.atomic():
            adj.status = "approved"
            adj.approved_by = request.user
            adj.approved_at = timezone.now()
            adj.save(update_fields=["status", "approved_by", "approved_at"])
            _apply_adjustment(adj, request.user)
        alog.log_stock_adjustment_approved(
            request, str(adj.pk), f"Stock adjustment #{adj.pk} approved and applied."
        )
        messages.success(request, f"Adjustment #{adj.pk} approved and applied.")
    return redirect("inventory:adjustment_detail", pk=pk)


@login_required
@require_role("administrator")
def adjustment_reject(request, pk):
    adj = get_object_or_404(StockAdjustment, pk=pk, status="draft")
    if request.method == "POST":
        reason = request.POST.get("rejection_reason", "").strip()
        if not reason:
            messages.error(request, "A rejection reason is required.")
            return redirect("inventory:adjustment_detail", pk=pk)
        adj.status = "rejected"
        adj.rejection_reason = reason
        adj.approved_by = request.user
        adj.approved_at = timezone.now()
        adj.save(
            update_fields=["status", "rejection_reason", "approved_by", "approved_at"]
        )
        alog.log_stock_adjustment_rejected(request, str(adj.pk), reason)
        messages.warning(request, f"Adjustment #{adj.pk} rejected.")
    return redirect("inventory:adjustment_detail", pk=pk)


# ── Internal helper ───────────────────────────────────────────────────────────


def _apply_adjustment(adj: StockAdjustment, user):
    """Apply an approved/auto-validated StockAdjustment to current_stock."""
    delta = adj.quantity if adj.adjustment_type == "increase" else -adj.quantity
    kwargs = dict(
        movement_type="adjustment",
        quantity=delta,
        reference_document=f"ADJ-{adj.pk}",
        notes=adj.reason,
        created_by=user,
    )
    if adj.target_type == "raw_material" and adj.raw_material:
        record_stock_movement(raw_material=adj.raw_material, **kwargs)
    elif adj.target_type == "finished_product" and adj.finished_product:
        record_stock_movement(finished_product=adj.finished_product, **kwargs)
