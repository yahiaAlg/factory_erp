"""
Production import-export resources.
"""

from import_export import resources
from .models import Formula, ProductionOrder


class FormulaResource(resources.ModelResource):
    class Meta:
        model = Formula
        fields = ('id', 'name', 'code', 'finished_product', 'output_quantity', 'output_unit', 'status', 'notes')


class ProductionOrderResource(resources.ModelResource):
    class Meta:
        model = ProductionOrder
        fields = ('id', 'order_number', 'product', 'formula', 'planned_quantity', 'planned_start_date',
                  'planned_end_date', 'priority', 'status', 'actual_quantity_produced', 'rejected_quantity')
