"""
clients/views.py — CRUD + status toggle.
Rule 8 enforcement: active-only filter is in ClientDeliveryNoteForm (sales).
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render

from audit_logs.utils import log
from core.utils import require_role
from .forms import ClientForm
from .models import Client


@login_required
@require_role("administrator", "sales_staff", "accountant", "manager")
def client_list(request):
    qs = Client.objects.all()
    status = request.GET.get("status", "")
    q = request.GET.get("q", "").strip()
    if status in ("active", "inactive"):
        qs = qs.filter(status=status)
    if q:
        qs = qs.filter(name__icontains=q) | qs.filter(code__icontains=q)
    paginator = Paginator(qs.order_by("name"), 25)
    return render(
        request,
        "clients/list.html",
        {
            "page_obj": paginator.get_page(request.GET.get("page")),
            "filters": {"status": status, "q": q},
        },
    )


@login_required
@require_role("administrator", "sales_staff", "manager")
def client_detail(request, pk):
    client = get_object_or_404(Client, pk=pk)
    from sales.models import ClientDeliveryNote, ClientInvoice

    notes = ClientDeliveryNote.objects.filter(client=client).order_by("-delivery_date")[
        :10
    ]
    invoices = ClientInvoice.objects.filter(client=client).order_by("-invoice_date")[
        :10
    ]
    return render(
        request,
        "clients/detail.html",
        {
            "client": client,
            "notes": notes,
            "invoices": invoices,
        },
    )


@login_required
@require_role("administrator", "sales_staff", "manager")
def client_create(request):
    form = ClientForm(request.POST or None)
    if form.is_valid():
        client = form.save()
        log(
            request,
            "created",
            "clients",
            client.code,
            f"Client '{client.name}' created.",
        )
        messages.success(request, f"Client '{client.name}' created.")
        return redirect("clients:detail", pk=client.pk)
    return render(request, "clients/form.html", {"form": form, "title": "Add Client"})


@login_required
@require_role("administrator", "sales_staff", "manager")
def client_edit(request, pk):
    client = get_object_or_404(Client, pk=pk)
    form = ClientForm(request.POST or None, instance=client)
    if form.is_valid():
        form.save()
        log(
            request,
            "edited",
            "clients",
            client.code,
            f"Client '{client.name}' updated.",
        )
        messages.success(request, "Client updated.")
        return redirect("clients:detail", pk=client.pk)
    return render(
        request,
        "clients/form.html",
        {"form": form, "title": f"Edit {client.name}", "client": client},
    )


@login_required
@require_role("administrator")
def client_toggle_status(request, pk):
    client = get_object_or_404(Client, pk=pk)
    if request.method == "POST":
        client.status = "inactive" if client.status == "active" else "active"
        client.save(update_fields=["status"])
        log(
            request,
            "edited",
            "clients",
            client.code,
            f"Client status set to '{client.status}'.",
        )
        messages.success(request, f"Client set to {client.status}.")
    return redirect("clients:detail", pk=client.pk)
