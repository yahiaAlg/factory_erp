"""
Reports URL patterns.
"""

from django.urls import path
from . import views

urlpatterns = [
    # Stock
    path('raw-material-stock/', views.raw_material_stock_report, name='raw_material_stock_report'),
    path('finished-product-stock/', views.finished_product_stock_report, name='finished_product_stock_report'),
    path('stock-movement/', views.stock_movement_report, name='stock_movement_report'),
    path('low-stock/', views.low_stock_alert_report, name='low_stock_alert_report'),

    # Purchasing
    path('supplier-delivery-summary/', views.supplier_delivery_summary, name='supplier_delivery_summary'),
    path('raw-material-received/', views.raw_material_received_report, name='raw_material_received_report'),

    # Production
    path('production-order-summary/', views.production_order_summary, name='production_order_summary'),
    path('production-efficiency/', views.production_efficiency_report, name='production_efficiency_report'),
    path('waste-rejects/', views.waste_rejects_report, name='waste_rejects_report'),
    path('raw-material-consumption/', views.raw_material_consumption_report, name='raw_material_consumption_report'),

    # Sales
    path('sales-by-client/', views.sales_by_client_report, name='sales_by_client_report'),
    path('sales-by-product/', views.sales_by_product_report, name='sales_by_product_report'),
    path('delivery-note-status/', views.delivery_note_status_report, name='delivery_note_status_report'),

    # Financial
    path('invoice-ageing/', views.invoice_ageing_report, name='invoice_ageing_report'),
    path('invoice-summary/', views.invoice_summary_report, name='invoice_summary_report'),
    path('revenue/', views.revenue_report, name='revenue_report'),
    path('payments-received/', views.payment_received_report, name='payment_received_report'),

    # Expenses
    path('expense-summary/', views.expense_summary_by_category, name='expense_summary_by_category'),
    path('expense-detail/', views.expense_detail_report, name='expense_detail_report'),
    path('monthly-expense-trend/', views.monthly_expense_trend, name='monthly_expense_trend'),

    # Profitability
    path('profitability/', views.profitability_overview, name='profitability_overview'),
]
