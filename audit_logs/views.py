"""
AuditLogs views.
"""

from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from .models import AuditLog


@login_required
def full_audit_log(request):
    if not request.user.profile.is_administrator():
        messages.error(request, 'Permission denied.')
        return redirect('dashboard')
    logs = AuditLog.objects.select_related('user').all()
    return render(request, 'audit_logs/full_log.html', {'logs': logs})


@login_required
def missing_proof_report(request):
    if not request.user.profile.is_administrator():
        messages.error(request, 'Permission denied.')
        return redirect('dashboard')
    logs = AuditLog.objects.filter(proof_document='no').order_by('-timestamp')
    return render(request, 'audit_logs/missing_proof.html', {'logs': logs})


@login_required
def stock_adjustment_history(request):
    if not request.user.profile.is_administrator():
        messages.error(request, 'Permission denied.')
        return redirect('dashboard')
    logs = AuditLog.objects.filter(
        event_type__in=['stock_adjustment_created', 'stock_adjustment_approved', 'stock_adjustment_rejected']
    ).order_by('-timestamp')
    return render(request, 'audit_logs/adjustment_history.html', {'logs': logs})


@login_required
def user_activity_report(request):
    if not request.user.profile.is_administrator():
        messages.error(request, 'Permission denied.')
        return redirect('dashboard')
    from django.contrib.auth.models import User
    user_id = request.GET.get('user_id')
    logs = AuditLog.objects.all().order_by('-timestamp')
    if user_id:
        logs = logs.filter(user_id=user_id)
    users = User.objects.select_related('profile').all()
    return render(request, 'audit_logs/user_activity.html', {'logs': logs, 'users': users})


@login_required
def override_correction_report(request):
    if not request.user.profile.is_administrator():
        messages.error(request, 'Permission denied.')
        return redirect('dashboard')
    logs = AuditLog.objects.filter(event_type='admin_override').order_by('-timestamp')
    return render(request, 'audit_logs/override_report.html', {'logs': logs})
