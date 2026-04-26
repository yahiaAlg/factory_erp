"""
Inventory import-export resources.
"""

from import_export import resources
from .models import RawMaterial, FinishedProduct


class RawMaterialResource(resources.ModelResource):
    class Meta:
        model = RawMaterial
        fields = ('id', 'name', 'code', 'category', 'unit_of_measure', 'minimum_stock_level', 'current_stock', 'notes', 'status')


class FinishedProductResource(resources.ModelResource):
    class Meta:
        model = FinishedProduct
        fields = ('id', 'name', 'code', 'category', 'unit_of_measure', 'sales_price', 'minimum_stock_level', 'current_stock', 'notes', 'status')
