from django.contrib import admin
from .models import Product
@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("sku", "name", "company", "sale_price", "vat_rate", "active")
    list_filter = ("company", "active")
    search_fields = ("sku", "name")
