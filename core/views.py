"""
core/views.py

Covers:
  - Dashboard (role-aware summary cards)
  - CompanyInformation singleton edit
  - Settings singleton edit
  - User list / create / edit / delete (Administrator only)
  - Login / Logout (thin wrappers around Django auth)
"""

from django.contrib import messages
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from audit_logs.utils import log, log_role_changed
from core.utils import require_role, user_has_role
from .forms import CompanyInformationForm, ProfileForm, SettingsForm, UserCreateForm
from .models import CompanyInformation, Profile, Settings


# ── Auth ──────────────────────────────────────────────────────────────────────


def login_view(request):
    if request.user.is_authenticated:
        return redirect("core:dashboard")
    error = None
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            log(request, "login", "core", username, f"User '{username}' logged in.")
            return redirect(request.GET.get("next", "core:dashboard"))
        else:
            log(
                request,
                "failed_login",
                "core",
                username,
                f"Failed login attempt for username '{username}'.",
            )
            error = "Invalid username or password."
    return render(request, "core/login.html", {"error": error})


@login_required
def logout_view(request):
    username = request.user.username
    log(request, "logout", "core", username, f"User '{username}' logged out.")
    logout(request)
    return redirect("core:login")


# ── Dashboard ─────────────────────────────────────────────────────────────────


@login_required
def dashboard(request):
    from inventory.utils import low_stock_raw_materials, low_stock_finished_products
    from inventory.models import StockAdjustment
    from production.models import ProductionOrder
    from suppliers.models import SupplierDeliveryNote, SupplierInvoice
    from sales.models import ClientDeliveryNote, ClientInvoice
    from expenses.models import Expense

    ctx = {}

    # Low-stock alerts (everyone)
    settings = Settings.load()
    if settings.low_stock_alert_enabled:
        ctx["low_raw_materials"] = low_stock_raw_materials()[:5]
        ctx["low_finished_products"] = low_stock_finished_products()[:5]

    role = getattr(getattr(request.user, "profile", None), "role", None)

    if user_has_role(request.user, "administrator", "manager"):
        ctx["pending_adjustments"] = StockAdjustment.objects.filter(
            status="draft"
        ).count()
        ctx["pending_expenses"] = Expense.objects.filter(status="draft").count()
        ctx["open_supplier_invoices"] = SupplierInvoice.objects.filter(
            status__in=["issued", "partially_paid"]
        ).count()
        ctx["open_client_invoices"] = ClientInvoice.objects.filter(
            status__in=["issued", "partially_paid"]
        ).count()
        ctx["active_production_orders"] = ProductionOrder.objects.filter(
            status__in=["confirmed", "in_progress"]
        ).count()

    if user_has_role(request.user, "storekeeper", "administrator", "manager"):
        ctx["draft_supplier_notes"] = SupplierDeliveryNote.objects.filter(
            status="draft"
        ).count()
        ctx["pending_adjustments"] = ctx.get(
            "pending_adjustments",
            StockAdjustment.objects.filter(status="draft").count(),
        )

    if user_has_role(request.user, "production_manager", "administrator", "manager"):
        ctx["active_orders"] = ProductionOrder.objects.filter(
            status__in=["confirmed", "in_progress"]
        ).order_by("-created_at")[:5]

    if user_has_role(request.user, "sales_staff", "administrator", "manager"):
        ctx["draft_delivery_notes"] = ClientDeliveryNote.objects.filter(
            status="draft"
        ).count()

    if user_has_role(request.user, "accountant", "administrator", "manager"):
        ctx["unpaid_invoices"] = (
            ClientInvoice.objects.filter(
                status__in=["issued", "partially_paid"]
            ).aggregate(total=Sum("balance_due"))["total"]
            or 0
        )
        ctx["pending_expenses"] = ctx.get(
            "pending_expenses",
            Expense.objects.filter(status="draft").count(),
        )

    return render(request, "core/dashboard.html", ctx)


# ── Company Information ───────────────────────────────────────────────────────


@login_required
@require_role("administrator")
def company_info_edit(request):
    instance = CompanyInformation.load()
    form = CompanyInformationForm(
        request.POST or None, request.FILES or None, instance=instance
    )
    if form.is_valid():
        form.save()
        log(
            request,
            "edited",
            "core",
            "CompanyInformation",
            "Company information updated.",
        )
        messages.success(request, "Company information saved.")
        return redirect("core:company_info")
    return render(request, "core/company_info_form.html", {"form": form})


# ── System Settings ───────────────────────────────────────────────────────────


@login_required
@require_role("administrator")
def settings_edit(request):
    instance = Settings.load()
    form = SettingsForm(request.POST or None, instance=instance)
    if form.is_valid():
        form.save()
        log(request, "edited", "core", "Settings", "System settings updated.")
        messages.success(request, "Settings saved.")
        return redirect("core:settings")
    return render(
        request, "core/settings_form.html", {"form": form, "instance": instance}
    )


# ── User Management ───────────────────────────────────────────────────────────


@login_required
@require_role("administrator")
def user_list(request):
    users = User.objects.select_related("profile").order_by("username")
    return render(request, "core/user_list.html", {"users": users})


@login_required
@require_role("administrator")
def user_create(request):
    form = UserCreateForm(request.POST or None)
    if form.is_valid():
        user = form.save()
        log(
            request,
            "created",
            "core",
            user.username,
            f"User '{user.username}' created with role '{user.profile.role}'.",
        )
        messages.success(request, f"User '{user.username}' created.")
        return redirect("core:user_list")
    return render(
        request, "core/user_form.html", {"form": form, "title": "Create User"}
    )


@login_required
@require_role("administrator")
def user_edit(request, pk):
    target_user = get_object_or_404(User, pk=pk)
    profile = target_user.profile
    old_role = profile.role
    form = ProfileForm(request.POST or None, instance=profile)
    if form.is_valid():
        form.save()
        new_role = form.cleaned_data["role"]
        if old_role != new_role:
            log_role_changed(request, target_user.username, old_role, new_role)
        messages.success(request, "User profile updated.")
        return redirect("core:user_list")
    return render(
        request,
        "core/user_form.html",
        {
            "form": form,
            "title": f"Edit User: {target_user.username}",
            "target_user": target_user,
        },
    )


@login_required
@require_role("administrator")
def user_delete(request, pk):
    target_user = get_object_or_404(User, pk=pk)
    if target_user == request.user:
        messages.error(request, "You cannot delete your own account.")
        return redirect("core:user_list")
    if request.method == "POST":
        username = target_user.username
        target_user.delete()
        log(request, "cancelled", "core", username, f"User '{username}' deleted.")
        messages.success(request, f"User '{username}' deleted.")
        return redirect("core:user_list")
    return render(
        request, "core/user_confirm_delete.html", {"target_user": target_user}
    )


@login_required
@require_role("administrator")
def user_toggle_active(request, pk):
    """Activate or deactivate a Django user account."""
    target_user = get_object_or_404(User, pk=pk)
    if target_user == request.user:
        messages.error(request, "You cannot deactivate your own account.")
        return redirect("core:user_list")
    if request.method == "POST":
        target_user.is_active = not target_user.is_active
        target_user.save(update_fields=["is_active"])
        action = "activated" if target_user.is_active else "deactivated"
        log(
            request,
            "role_changed",
            "core",
            target_user.username,
            f"User account {action}.",
        )
        messages.success(request, f"User '{target_user.username}' {action}.")
    return redirect("core:user_list")
