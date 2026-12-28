
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.accounting.chart_services import initialize_company_chart
from apps.accounting.models import (
    ChartOfAccounts,
    ChartOfAccountsAccount,
)
from apps.accounting.setup import initialize_accounting
from apps.documents.template_services import (
    initialize_company_document_templates,
)

from .document_services import initialize_document_sequences
from .models import (
    Company,
    CompanyMembership,
    CompanySetting,
    CompanyGroup,
    CompanyGroupPermission,
    CompanyMembershipGroup,
)


# ============================================================
# GRUPOS INICIALES DEL ERP
# ============================================================

DEFAULT_COMPANY_GROUPS = [
    {
        "code": "admin",
        "name": "Administrador de empresa",
        "description": "Administración completa de la empresa.",
        "permissions": ["*"],
    },
    {
        "code": "management",
        "name": "Dirección / Gerencia",
        "description": "Acceso de dirección y consulta general.",
        "permissions": [
            "contacts.view",
            "catalog.view",
            "sales.view",
            "purchases.view",
            "accounting.view",
            "treasury.view",
            "reports.view",
        ],
    },
    {
        "code": "accounting",
        "name": "Contabilidad",
        "description": "Gestión contable, libros y balances.",
        "permissions": [
            "accounting.view",
            "accounting.create",
            "accounting.edit",
            "accounting.post",
            "accounting.accounts.view",
            "treasury.view",
            "reports.view",
        ],
    },
    {
        "code": "billing",
        "name": "Facturación",
        "description": "Gestión de facturas de compra y venta.",
        "permissions": [
            "contacts.view",
            "catalog.view",
            "sales.view",
            "sales.create",
            "sales.invoice",
            "sales.cancel",
            "purchases.view",
            "purchases.create",
            "purchases.invoice",
        ],
    },
    {
        "code": "purchases",
        "name": "Compras",
        "description": "Gestión de proveedores y documentos de compra.",
        "permissions": [
            "contacts.view",
            "catalog.view",
            "purchases.view",
            "purchases.create",
            "purchases.edit",
            "purchases.confirm",
            "purchases.receive",
        ],
    },
    {
        "code": "sales",
        "name": "Ventas",
        "description": "Gestión comercial y documentos de venta.",
        "permissions": [
            "contacts.view",
            "catalog.view",
            "sales.view",
            "sales.create",
            "sales.edit",
            "sales.confirm",
            "sales.deliver",
            "sales.cancel",
        ],
    },
    {
        "code": "warehouse",
        "name": "Almacén",
        "description": "Gestión de productos y existencias.",
        "permissions": [
            "catalog.view",
            "catalog.edit",
            "inventory.view",
            "inventory.move",
            "inventory.adjust",
            "purchases.view",
            "purchases.receive",
            "sales.view",
            "sales.deliver",
        ],
    },
    {
        "code": "treasury",
        "name": "Tesorería",
        "description": "Gestión de bancos, cajas, cobros y pagos.",
        "permissions": [
            "accounting.view",
            "treasury.view",
            "treasury.create",
            "treasury.edit",
            "treasury.reconcile",
        ],
    },
    {
        "code": "consultation",
        "name": "Consulta",
        "description": "Acceso de solo lectura a la información autorizada.",
        "permissions": [
            "contacts.view",
            "catalog.view",
            "sales.view",
            "purchases.view",
            "accounting.view",
            "treasury.view",
            "reports.view",
        ],
    },
]


# ============================================================
# CREAR LOS GRUPOS INICIALES DE UNA EMPRESA
# ============================================================

@transaction.atomic
def initialize_company_groups(company):
    """
    Crea los grupos iniciales del ERP para una empresa.

    Es idempotente: puede ejecutarse varias veces sin
    duplicar grupos ni permisos existentes.
    """

    if company is None or not company.pk:
        raise ValidationError(
            "Debes indicar una empresa guardada."
        )

    created_groups = 0
    created_permissions = 0

    groups_by_code = {}

    for group_data in DEFAULT_COMPANY_GROUPS:
        group, created = CompanyGroup.objects.get_or_create(
            company=company,
            code=group_data["code"],
            defaults={
                "name": group_data["name"],
                "description": group_data["description"],
                "is_system": True,
                "active": True,
            },
        )

        if created:
            created_groups += 1
        else:
            # No sobrescribimos los nombres ni permisos
            # que una empresa ya haya personalizado.
            if not group.is_system:
                raise ValidationError(
                    f"El código de grupo {group.code} ya existe "
                    "como grupo personalizado."
                )

        groups_by_code[group_data["code"]] = group

        for permission_code in group_data["permissions"]:
            _, permission_created = (
                CompanyGroupPermission.objects.get_or_create(
                    group=group,
                    permission_code=permission_code,
                )
            )

            if permission_created:
                created_permissions += 1

    return {
        "created_groups": created_groups,
        "created_permissions": created_permissions,
        "groups": groups_by_code,
    }


# ============================================================
# ALTA E INICIALIZACIÓN COMPLETA DE UNA EMPRESA
# ============================================================

@transaction.atomic
def create_company_with_initial_setup(*, user, company_data):
    """
    Crea una empresa y prepara automáticamente su entorno inicial.

    Solo los administradores generales pueden crear empresas.

    Todas las operaciones se ejecutan dentro de una transacción.
    Si cualquier operación falla, se revierte todo.
    """

    # --------------------------------------------------------
    # 1. VALIDAR Y BLOQUEAR EL USUARIO
    # --------------------------------------------------------

    if user is None or getattr(user, "pk", None) is None:
        raise ValidationError(
            "Debes indicar un usuario registrado."
        )

    User = get_user_model()

    try:
        user = (
            User.objects
            .select_for_update()
            .get(pk=user.pk)
        )
    except User.DoesNotExist:
        raise ValidationError(
            "El usuario indicado ya no existe."
        )

    if not user.is_active or not user.active:
        raise ValidationError(
            "El usuario está desactivado y no puede crear empresas."
        )

    if not user.is_general_admin:
        raise ValidationError(
            "No tienes permisos para crear empresas. "
            "Esta operación está reservada a los administradores "
            "generales del ERP."
        )

    # --------------------------------------------------------
    # 2. VALIDAR LOS DATOS DE LA EMPRESA
    # --------------------------------------------------------

    if not isinstance(company_data, dict):
        raise ValidationError(
            "Los datos de la empresa deben proporcionarse "
            "en forma de diccionario."
        )

    company_data = company_data.copy()

    if not isinstance(company_data.get("name"), str):
        raise ValidationError(
            "El nombre de la empresa es obligatorio."
        )

    company_data["name"] = company_data["name"].strip()

    if not company_data["name"]:
        raise ValidationError(
            "El nombre de la empresa es obligatorio."
        )

    allowed_fields = {
        "name",
        "legal_name",
        "tax_id",
        "address",
        "postal_code",
        "city",
        "province",
        "country",
        "email",
        "phone",
        "website",
        "logo",
        "currency",
        "language",
        "timezone",
        "fiscal_year_start_month",
    }

    unknown_fields = set(company_data.keys()) - allowed_fields

    if unknown_fields:
        raise ValidationError(
            "Se han recibido campos no permitidos: "
            + ", ".join(sorted(unknown_fields))
        )

    # --------------------------------------------------------
    # 3. LOCALIZAR EL PGC ESPAÑOL PREDETERMINADO
    # --------------------------------------------------------

    default_charts = list(
        ChartOfAccounts.objects
        .select_for_update()
        .filter(
            is_default=True,
            active=True,
            country="ES",
        )
        .order_by("id")[:2]
    )

    if not default_charts:
        raise ValidationError(
            "No existe un plan contable español activo "
            "marcado como predeterminado."
        )

    if len(default_charts) > 1:
        raise ValidationError(
            "Existe más de un plan contable español "
            "predeterminado. Debes corregir esa configuración "
            "antes de crear empresas."
        )

    default_chart = default_charts[0]

    # --------------------------------------------------------
    # 4. COMPROBAR EL CATÁLOGO MAESTRO
    # --------------------------------------------------------

    master_account_count = (
        ChartOfAccountsAccount.objects
        .filter(chart=default_chart)
        .count()
    )

    if master_account_count == 0:
        raise ValidationError(
            "El plan contable predeterminado no contiene "
            "cuentas. No se puede crear la empresa."
        )

    # --------------------------------------------------------
    # 5. CREAR LA EMPRESA
    # --------------------------------------------------------

    company = Company(
        **company_data,
        chart_of_accounts=default_chart,
        active=True,
    )

    company.full_clean()
    company.save()

    # --------------------------------------------------------
    # 5.1. CREAR LA PLANTILLA PREDETERMINADA
    # --------------------------------------------------------

    document_template = initialize_company_document_templates(
        company
    )

    # --------------------------------------------------------
    # 6. CREAR LA CONFIGURACIÓN INICIAL
    # --------------------------------------------------------

    company_setting = CompanySetting.objects.create(
        company=company,
    )

    # --------------------------------------------------------
    # 7. CREAR LA MEMBRESÍA DEL ADMINISTRADOR
    # --------------------------------------------------------

    membership = CompanyMembership.objects.create(
        user=user,
        company=company,
        role="admin",
        active=True,
    )

    # --------------------------------------------------------
    # 8. CREAR GRUPOS Y PERMISOS INICIALES
    # --------------------------------------------------------

    groups_result = initialize_company_groups(company)

    admin_group = groups_result["groups"].get("admin")

    if admin_group is None:
        raise ValidationError(
            "No se ha podido crear el grupo Administrador de empresa."
        )

    CompanyMembershipGroup.objects.create(
        membership=membership,
        group=admin_group,
    )

    # --------------------------------------------------------
    # 9. COPIAR EL PLAN CONTABLE DE LA EMPRESA
    # --------------------------------------------------------

    chart_result = initialize_company_chart(company)

    if chart_result["already_initialized"]:
        raise ValidationError(
            "La empresa recién creada ya contiene una "
            "inicialización contable inesperada."
        )

    if chart_result["created"] != master_account_count:
        raise ValidationError(
            "El número de cuentas copiadas no coincide "
            "con el catálogo maestro. Se ha cancelado "
            "la creación de la empresa."
        )

    # --------------------------------------------------------
    # 10. CREAR DIARIOS Y SECUENCIAS CONTABLES
    # --------------------------------------------------------

    accounting_result = initialize_accounting(company)

    # --------------------------------------------------------
    # 11. CREAR SECUENCIAS COMERCIALES
    # --------------------------------------------------------

    document_result = initialize_document_sequences(company)

    # --------------------------------------------------------
    # 12. DEVOLVER EL RESULTADO
    # --------------------------------------------------------

    return {
        "company": company,
        "company_setting": company_setting,
        "document_template": document_template,
        "membership": membership,
        "groups_result": groups_result,
        "chart": default_chart,
        "chart_result": chart_result,
        "accounting_result": accounting_result,
        "document_result": document_result,
        "message": (
            "La empresa se ha creado e inicializado "
            "correctamente, incluidos sus grupos de usuarios "
            "y su plantilla predeterminada de documentos."
        ),
    }
