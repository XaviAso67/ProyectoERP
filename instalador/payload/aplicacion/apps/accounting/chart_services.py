
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.accounts.models import Company

from .models import Account, ChartOfAccounts, ChartOfAccountsAccount


# ============================================================
# INICIALIZACIÓN DEL PLAN CONTABLE DE UNA EMPRESA
# ============================================================

@transaction.atomic
def initialize_company_chart(company):
    """
    Copia el catálogo maestro asignado a una empresa.

    Características:
    - Copia todas las cuentas, agrupadoras y finales.
    - Conserva la jerarquía original.
    - Vincula cada cuenta local con su cuenta maestra.
    - No sobrescribe cuentas existentes.
    - No duplica una copia completa ya realizada.
    - Conserva las cuentas propias de la empresa.
    - Revierte toda la operación si se produce un error.
    """

    if not isinstance(company, Company) or company.pk is None:
        raise ValidationError(
            "Debes indicar una empresa existente."
        )

    # Bloqueamos la empresa para evitar inicializaciones
    # simultáneas sobre el mismo registro.
    company = (
        Company.objects
        .select_for_update()
        .select_related("chart_of_accounts")
        .get(pk=company.pk)
    )

    if not company.active:
        raise ValidationError(
            "No se puede inicializar el plan contable "
            "de una empresa inactiva."
        )

    if not company.chart_of_accounts_id:
        raise ValidationError(
            "La empresa no tiene asignado ningún plan contable."
        )

    # Bloqueamos el plan maestro durante la operación.
    chart = (
        ChartOfAccounts.objects
        .select_for_update()
        .get(pk=company.chart_of_accounts_id)
    )

    if not chart.active:
        raise ValidationError(
            "El plan contable seleccionado está inactivo."
        )

    # Recuperamos todas las cuentas maestras.
    master_accounts = list(
        ChartOfAccountsAccount.objects
        .filter(chart=chart)
        .order_by("sort_order", "code")
    )

    if not master_accounts:
        raise ValidationError(
            "El plan contable seleccionado no contiene cuentas."
        )

    master_ids = {
        account.pk
        for account in master_accounts
    }

    # Comprobamos que todos los padres pertenecen
    # al mismo plan maestro.
    invalid_parents = [
        account.code
        for account in master_accounts
        if (
            account.parent_id is not None
            and account.parent_id not in master_ids
        )
    ]

    if invalid_parents:
        raise ValidationError(
            "El plan maestro contiene cuentas con padres "
            "pertenecientes a otro plan o inexistentes: "
            + ", ".join(invalid_parents[:20])
        )

    # --------------------------------------------------------
    # PROTECCIÓN CONTRA DUPLICADOS Y COPIAS INCOMPLETAS
    # --------------------------------------------------------

    existing_accounts = Account.objects.filter(
        company=company
    )

    existing_count = existing_accounts.count()

    if existing_count:
        # No permitimos mezclar copias procedentes de
        # diferentes planes maestros en una misma empresa.
        other_master_accounts = existing_accounts.filter(
            source_chart_account__isnull=False
        ).exclude(
            source_chart_account__chart=chart
        )

        if other_master_accounts.exists():
            raise ValidationError(
                "La empresa contiene cuentas procedentes "
                "de otro plan maestro. No se ha modificado "
                "ningún registro."
            )

        existing_master_ids = list(
            existing_accounts
            .filter(
                source_chart_account__chart=chart
            )
            .values_list(
                "source_chart_account_id",
                flat=True,
            )
        )

        existing_master_set = set(existing_master_ids)

        # Detectamos referencias duplicadas.
        has_duplicates = (
            len(existing_master_ids)
            != len(existing_master_set)
        )

        # Si existe la copia completa, comprobamos
        # que cada cuenta maestra tenga una única cuenta local.
        if (
            not has_duplicates
            and len(existing_master_ids) == len(master_ids)
            and existing_master_set == master_ids
        ):
            return {
                "company": company,
                "chart": chart,
                "created": 0,
                "groups": sum(
                    1 for account in master_accounts
                    if account.is_group
                ),
                "final_accounts": sum(
                    1 for account in master_accounts
                    if not account.is_group
                ),
                "already_initialized": True,
                "message": (
                    "El plan contable de esta empresa "
                    "ya estaba inicializado. No se han "
                    "modificado sus cuentas."
                ),
            }

        raise ValidationError(
            "La empresa ya contiene cuentas contables, "
            "pero no tiene una copia completa y coherente "
            "del plan maestro seleccionado. No se ha "
            "modificado ningún registro. Revisa las "
            "cuentas existentes antes de continuar."
        )

    # --------------------------------------------------------
    # PRIMERA FASE: CREAR TODAS LAS CUENTAS SIN PADRE
    # --------------------------------------------------------

    local_accounts = [
        Account(
            company=company,
            source_chart_account=master,
            parent=None,
            code=master.code,
            name=master.name,
            description=master.description,
            account_type=master.account_type,
            normal_balance=master.normal_balance,
            is_group=master.is_group,
            active=master.active,
        )
        for master in master_accounts
    ]

    Account.objects.bulk_create(
        local_accounts,
        batch_size=200,
    )

    # Recuperamos los registros creados para obtener
    # sus identificadores locales.
    created_accounts = list(
        Account.objects
        .filter(
            company=company,
            source_chart_account__chart=chart,
        )
        .select_related("source_chart_account")
    )

    if len(created_accounts) != len(master_accounts):
        raise ValidationError(
            "No se han podido verificar todas las cuentas "
            "creadas. La operación se ha cancelado."
        )

    # Mapa: identificador de cuenta maestra -> cuenta local.
    local_by_master_id = {
        account.source_chart_account_id: account
        for account in created_accounts
    }

    if (
        len(local_by_master_id) != len(master_ids)
        or set(local_by_master_id) != master_ids
    ):
        raise ValidationError(
            "La correspondencia entre cuentas maestras "
            "y cuentas de empresa no es completa."
        )

    # --------------------------------------------------------
    # SEGUNDA FASE: RECONSTRUIR LA JERARQUÍA
    # --------------------------------------------------------

    for local_account in created_accounts:
        master = local_account.source_chart_account

        if master.parent_id is not None:
            local_account.parent = local_by_master_id[
                master.parent_id
            ]

    Account.objects.bulk_update(
        created_accounts,
        ["parent"],
        batch_size=200,
    )

    # --------------------------------------------------------
    # TERCERA FASE: VERIFICAR LA JERARQUÍA RECONSTRUIDA
    # --------------------------------------------------------

    invalid_local_parents = []

    for local_account in created_accounts:
        master = local_account.source_chart_account

        expected_parent_id = master.parent_id

        actual_parent_master_id = (
            local_account.parent.source_chart_account_id
            if local_account.parent_id is not None
            else None
        )

        if actual_parent_master_id != expected_parent_id:
            invalid_local_parents.append(master.code)

    if invalid_local_parents:
        raise ValidationError(
            "La jerarquía de las cuentas copiadas no coincide "
            "con el plan maestro: "
            + ", ".join(invalid_local_parents[:20])
        )

    # --------------------------------------------------------
    # RESULTADO
    # --------------------------------------------------------

    group_count = sum(
        1 for account in master_accounts
        if account.is_group
    )

    final_count = len(master_accounts) - group_count

    return {
        "company": company,
        "chart": chart,
        "created": len(created_accounts),
        "groups": group_count,
        "final_accounts": final_count,
        "already_initialized": False,
        "message": "Plan contable copiado correctamente.",
    }
