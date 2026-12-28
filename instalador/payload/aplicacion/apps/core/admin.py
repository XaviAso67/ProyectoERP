
from django.contrib import admin

from .models import InstallationConfig


@admin.register(InstallationConfig)
class InstallationConfigAdmin(admin.ModelAdmin):
    list_display = (
        "installation_name",
        "country",
        "currency",
        "language",
        "setup_completed",
    )

    readonly_fields = (
        "created_at",
        "updated_at",
        "setup_completed_at",
    )

    def has_add_permission(self, request):
        return not InstallationConfig.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
