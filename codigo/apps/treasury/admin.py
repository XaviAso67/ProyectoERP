
from django.contrib import admin

from .models import BankAccount, CashRegister


@admin.register(BankAccount)
class BankAccountAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "bank_name",
        "company",
        "iban",
        "currency",
        "accounting_account",
        "journal",
        "is_default_for_receipts",
        "is_default_for_payments",
        "active",
    )

    list_filter = (
        "company",
        "currency",
        "active",
        "is_default_for_receipts",
        "is_default_for_payments",
    )

    search_fields = (
        "name",
        "bank_name",
        "account_holder",
        "iban",
        "bic",
        "company__name",
        "accounting_account__code",
        "accounting_account__name",
    )

    list_select_related = (
        "company",
        "accounting_account",
        "journal",
    )

    readonly_fields = (
        "created_at",
        "updated_at",
    )

    fieldsets = (
        (
            "Identificación",
            {
                "fields": (
                    "company",
                    "name",
                    "bank_name",
                    "account_holder",
                )
            },
        ),
        (
            "Datos bancarios",
            {
                "fields": (
                    "iban",
                    "bic",
                    "currency",
                )
            },
        ),
        (
            "Contabilidad",
            {
                "fields": (
                    "accounting_account",
                    "journal",
                )
            },
        ),
        (
            "Configuración",
            {
                "fields": (
                    "is_default_for_receipts",
                    "is_default_for_payments",
                    "active",
                    "notes",
                )
            },
        ),
        (
            "Auditoría",
            {
                "fields": (
                    "created_at",
                    "updated_at",
                ),
                "classes": ("collapse",),
            },
        ),
    )


@admin.register(CashRegister)
class CashRegisterAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "company",
        "location",
        "currency",
        "accounting_account",
        "journal",
        "is_default_for_receipts",
        "is_default_for_payments",
        "active",
    )

    list_filter = (
        "company",
        "currency",
        "active",
        "is_default_for_receipts",
        "is_default_for_payments",
    )

    search_fields = (
        "name",
        "location",
        "company__name",
        "accounting_account__code",
        "accounting_account__name",
    )

    list_select_related = (
        "company",
        "accounting_account",
        "journal",
    )

    readonly_fields = (
        "created_at",
        "updated_at",
    )

    fieldsets = (
        (
            "Identificación",
            {
                "fields": (
                    "company",
                    "name",
                    "location",
                    "currency",
                )
            },
        ),
        (
            "Contabilidad",
            {
                "fields": (
                    "accounting_account",
                    "journal",
                )
            },
        ),
        (
            "Configuración",
            {
                "fields": (
                    "is_default_for_receipts",
                    "is_default_for_payments",
                    "active",
                    "notes",
                )
            },
        ),
        (
            "Auditoría",
            {
                "fields": (
                    "created_at",
                    "updated_at",
                ),
                "classes": ("collapse",),
            },
        ),
    )
