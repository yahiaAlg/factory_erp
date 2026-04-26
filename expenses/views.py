"""
expenses/views.py

ExpenseCategory: CRUD.
Expense: create → (draft|validated) → approve/reject.

Rules:
  Rule 19 — category + amount > 0 (form)
  Rule 20 — above threshold stays draft; below → auto-validated
  Rule 26 — proof doc mandatory above threshold (form)
  §11.4  — rejection reason required (form)
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

import audit_logs.utils as alog
from core.utils import require_role
from .forms import ExpenseApprovalForm, ExpenseCategoryForm, ExpenseForm
from .models import Expense, ExpenseCategory
from .utils import resolve_initial_status


# ── Expense Categories ────────────────────────────────────────────────────────


@login_required
@require_role("administrator", "accountant", "manager")
def category_list(request):
    qs = ExpenseCategory.objects.order_by("name")
    return render(request, "expenses/category_list.html", {"categories": qs})


@login_required
@require_role("administrator")
def category_create(request):
    form = ExpenseCategoryForm(request.POST or None)
    if form.is_valid():
        cat = form.save()
        alog.log(
            request,
            "created",
            "expenses",
            cat.name,
            f"Expense category '{cat.name}' created.",
        )
        messages.success(request, f"Category '{cat.name}' created.")
        return redirect("expenses:category_list")
    return render(
        request, "expenses/category_form.html", {"form": form, "title": "Add Category"}
    )


@login_required
@require_role("administrator")
def category_edit(request, pk):
    cat = get_object_or_404(ExpenseCategory, pk=pk)
    form = ExpenseCategoryForm(request.POST or None, instance=cat)
    if form.is_valid():
        form.save()
        alog.log(
            request, "edited", "expenses", cat.name, f"Category '{cat.name}' updated."
        )
        messages.success(request, "Category updated.")
        return redirect("expenses:category_list")
    return render(
        request,
        "expenses/category_form.html",
        {"form": form, "title": f"Edit {cat.name}"},
    )


# ── Expenses ──────────────────────────────────────────────────────────────────


@login_required
@require_role("administrator", "accountant", "manager")
def expense_list(request):
    qs = Expense.objects.select_related("category", "created_by", "approved_by")
    status = request.GET.get("status", "")
    category_id = request.GET.get("category", "")
    date_from = request.GET.get("date_from", "")
    date_to = request.GET.get("date_to", "")
    if status:
        qs = qs.filter(status=status)
    if category_id:
        qs = qs.filter(category_id=category_id)
    if date_from:
        qs = qs.filter(expense_date__gte=date_from)
    if date_to:
        qs = qs.filter(expense_date__lte=date_to)
    paginator = Paginator(qs.order_by("-expense_date"), 25)
    return render(
        request,
        "expenses/expense_list.html",
        {
            "page_obj": paginator.get_page(request.GET.get("page")),
            "filters": {
                "status": status,
                "category": category_id,
                "date_from": date_from,
                "date_to": date_to,
            },
            "categories": ExpenseCategory.objects.filter(active=True).order_by("name"),
            "STATUS_CHOICES": Expense.STATUS_CHOICES,
        },
    )


@login_required
@require_role("administrator", "accountant", "manager")
def expense_detail(request, pk):
    expense = get_object_or_404(
        Expense.objects.select_related("category", "created_by", "approved_by"), pk=pk
    )
    return render(request, "expenses/expense_detail.html", {"expense": expense})


@login_required
@require_role("administrator", "accountant")
def expense_create(request):
    """
    Rule 20: auto-validate if ≤ threshold; else keep draft for approval.
    Rule 26: proof doc mandatory above threshold (form validates this).
    """
    form = ExpenseForm(request.POST or None, request.FILES or None)
    if form.is_valid():
        expense = form.save(commit=False)
        expense.created_by = request.user
        expense.status = resolve_initial_status(expense.amount)
        expense.save()

        proof_present = bool(expense.proof_document)
        if not proof_present and expense.status == "validated":
            # Below-threshold, no proof — log it
            alog.log(
                request,
                "validated_without_proof",
                "expenses",
                str(expense.pk),
                f"Expense #{expense.pk} validated without proof (below threshold).",
            )
        else:
            alog.log(
                request,
                "created",
                "expenses",
                str(expense.pk),
                f"Expense #{expense.pk} created. Status: {expense.status}.",
                proof_document="yes" if proof_present else "no",
            )

        msg = (
            "Expense recorded and auto-validated."
            if expense.status == "validated"
            else "Expense submitted for approval."
        )
        messages.success(request, msg)
        return redirect("expenses:expense_detail", pk=expense.pk)
    return render(
        request, "expenses/expense_form.html", {"form": form, "title": "New Expense"}
    )


@login_required
@require_role("administrator", "accountant")
def expense_edit(request, pk):
    """Only draft expenses can be edited."""
    expense = get_object_or_404(Expense, pk=pk, status="draft")
    form = ExpenseForm(request.POST or None, request.FILES or None, instance=expense)
    if form.is_valid():
        form.save()
        alog.log(request, "edited", "expenses", str(expense.pk), "Expense updated.")
        messages.success(request, "Expense updated.")
        return redirect("expenses:expense_detail", pk=expense.pk)
    return render(
        request,
        "expenses/expense_form.html",
        {
            "form": form,
            "title": f"Edit Expense #{expense.pk}",
            "expense": expense,
        },
    )


@login_required
@require_role("administrator", "manager")
def expense_approve(request, pk):
    """Approve or reject a draft expense. §11.4 — rejection reason required."""
    expense = get_object_or_404(Expense, pk=pk, status="draft")
    form = ExpenseApprovalForm(request.POST or None, instance=expense)
    if form.is_valid():
        exp = form.save(commit=False)
        exp.approved_by = request.user
        exp.approved_at = timezone.now()
        exp.save()
        if exp.status == "validated":
            alog.log_expense_approved(request, str(expense.pk), expense.amount)
            messages.success(request, "Expense approved.")
        else:
            alog.log_expense_rejected(request, str(expense.pk), exp.rejection_reason)
            messages.warning(request, "Expense rejected.")
        return redirect("expenses:expense_detail", pk=expense.pk)
    return render(
        request,
        "expenses/expense_approve.html",
        {
            "expense": expense,
            "form": form,
        },
    )
