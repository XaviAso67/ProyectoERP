from django.contrib import admin
from .models import Contact
@admin.register(Contact)
class ContactAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "contact_type", "company", "active")
    list_filter = ("company", "contact_type", "active")
    search_fields = ("code", "name", "tax_id")
