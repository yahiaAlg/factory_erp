"""
Expenses URL patterns.
"""

from django.urls import path
from . import views

urlpatterns = [
    path('categories/', views.expense_category_list, name='expense_category_list'),
    path('categories/create/', views.expense_category_create, name='expense_category_create'),
    path('', views.expense_list, name='expense_list'),
    path('create/', views.expense_create, name='expense_create'),
    path('<int:pk>/approve/', views.expense_approve, name='expense_approve'),
    path('<int:pk>/reject/', views.expense_reject, name='expense_reject'),
]
