"""
AuditLogs URL patterns.
"""

from django.urls import path
from . import views

urlpatterns = [
    path('full-log/', views.full_audit_log, name='full_audit_log'),
    path('missing-proof/', views.missing_proof_report, name='missing_proof_report'),
    path('adjustment-history/', views.stock_adjustment_history, name='stock_adjustment_history'),
    path('user-activity/', views.user_activity_report, name='user_activity_report'),
    path('overrides/', views.override_correction_report, name='override_correction_report'),
]
