"""
Core URL patterns.
"""

from django.urls import path
from . import views

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('login/', views.user_login, name='login'),
    path('logout/', views.user_logout, name='logout'),
    path('company/', views.company_information_edit, name='company_information'),
    path('settings/', views.system_settings, name='system_settings'),
    path('users/', views.user_list, name='user_list'),
    path('users/create/', views.user_create, name='user_create'),
    path('users/<int:user_id>/edit/', views.user_edit, name='user_edit'),
    path('audit-dashboard/', views.audit_dashboard, name='audit_dashboard'),
    path('api/low-stock/', views.low_stock_api, name='low_stock_api'),
]
