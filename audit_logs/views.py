"""
audit_logs/views.py

Read-only list with filter by module, event_type, user, date range.
Administrator-only. Spec §18.
"""

from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.shortcuts import render

from core.utils import require_role
from .models import AuditLog


@login_required
@require_role("administrator", "manager")
def audit_log_list(request):
    qs = AuditLog.objects.select_related("user").order_by("-timestamp")

    # Filters
    module = request.GET.get("module", "").strip()
    event_type = request.GET.get("event_type", "").strip()
    username = request.GET.get("user", "").strip()
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()
    ref = request.GET.get("ref", "").strip()

    if module:
        qs = qs.filter(module=module)
    if event_type:
        qs = qs.filter(event_type=event_type)
    if username:
        qs = qs.filter(user__username__icontains=username)
    if date_from:
        qs = qs.filter(timestamp__date__gte=date_from)
    if date_to:
        qs = qs.filter(timestamp__date__lte=date_to)
    if ref:
        qs = qs.filter(record_reference__icontains=ref)

    paginator = Paginator(qs, 50)
    page = paginator.get_page(request.GET.get("page"))

    modules = (
        AuditLog.objects.values_list("module", flat=True).distinct().order_by("module")
    )
    event_types = AuditLog.EVENT_TYPE_CHOICES

    return render(
        request,
        "audit_logs/list.html",
        {
            "page_obj": page,
            "modules": modules,
            "event_types": event_types,
            "filters": {
                "module": module,
                "event_type": event_type,
                "user": username,
                "date_from": date_from,
                "date_to": date_to,
                "ref": ref,
            },
        },
    )
