"""
Expenses views.
"""

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils import timezone
from .models import ExpenseCategory, Expense
from .forms import ExpenseCategoryForm, ExpenseForm
from core.models import Settings
from audit_logs.models import AuditLog
from core.utils import get_client_ip


# ─── Expense Categories ───

@login_required
def expense_category_list(request):
    categories = ExpenseCategory.objects.all()
    return render(request, 'expenses/category_list.html', {'categories': categories})


@login_required
def expense_category_create(request):
    if not request.user.profile.is_administrator():
        messages.error(request, 'Permission denied.')
        return redirect('expense_category_list')
    if request.method == 'POST':
        form = ExpenseCategoryForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Category created.')
            return redirect('expense_category_list')
    else:
        form = ExpenseCategoryForm()
    return render(request, 'expenses/category_form.html', {'form': form})


# ─── Expenses ───

@login_required
def expense_list(request):
    expenses = Expense.objects.select_related('category').all()
    return render(request, 'expenses/expense_list.html', {'expenses': expenses})


@login_required
def expense_create(request):
    settings = Settings.load()
    if request.method == 'POST':
        form = ExpenseForm(request.POST, request.FILES)
        if form.is_valid():
            expense = form.save(commit=False)
            expense.created_by = request.user

            if expense.amount > settings.expense_approval_threshold:
                if not expense.proof_document:
                    messages.error(request, 'Proof document is mandatory for expenses above the approval threshold.')
                    return render(request, 'expenses/expense_form.html', {'form': form})
                expense.status = 'draft'
                messages.success(request, 'Expense submitted for approval.')
            else:
                expense.status = 'validated'
                expense.approved_by = request.user
                expense.approved_at = timezone.now()
                messages.success(request, 'Expense validated successfully.')

            if not expense.proof_document and expense.amount <= settings.expense_approval_threshold:
                AuditLog.log_event(
                    user=request.user, event_type='expense_without_proof', module='expenses',
                    record_reference=f'EXP-{expense.id}',
                    action_taken=f'Expense created without proof document (below threshold)',
                    ip_address=get_client_ip(request), proof_document='No',
                )

            expense.save()
            return redirect('expense_list')
    else:
        form = ExpenseForm()
    return render(request, 'expenses/expense_form.html', {'form': form})


@login_required
def expense_approve(request, pk):
    expense = get_object_or_404(Expense, pk=pk)
    if request.method != 'POST':
        return redirect('expense_list')
    if not request.user.profile.is_administrator() and not request.user.profile.is_manager():
        messages.error(request, 'Only Administrators or Managers can approve expenses.')
        return redirect('expense_list')
    if expense.status != 'draft':
        messages.error(request, 'Only draft expenses can be approved.')
        return redirect('expense_list')

    expense.status = 'validated'
    expense.approved_by = request.user
    expense.approved_at = timezone.now()
    expense.save()
    AuditLog.log_event(
        user=request.user, event_type='expense_approved', module='expenses',
        record_reference=f'EXP-{expense.id}',
        action_taken=f'Expense {expense.id} approved',
        ip_address=get_client_ip(request),
    )
    messages.success(request, 'Expense approved.')
    return redirect('expense_list')


@login_required
def expense_reject(request, pk):
    expense = get_object_or_404(Expense, pk=pk)
    if request.method != 'POST':
        return redirect('expense_list')
    if not request.user.profile.is_administrator() and not request.user.profile.is_manager():
        messages.error(request, 'Permission denied.')
        return redirect('expense_list')
    if expense.status != 'draft':
        messages.error(request, 'Only draft expenses can be rejected.')
        return redirect('expense_list')
    expense.status = 'rejected'
    expense.approved_by = request.user
    expense.approved_at = timezone.now()
    expense.save()
    messages.success(request, 'Expense rejected.')
    return redirect('expense_list')
