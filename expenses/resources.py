"""
Expenses import-export resources.
"""

from import_export import resources
from .models import Expense


class ExpenseResource(resources.ModelResource):
    class Meta:
        model = Expense
        fields = ('id', 'expense_date', 'category', 'description', 'amount', 'currency',
                  'supplier_payee', 'payment_method', 'reference_number', 'status')
