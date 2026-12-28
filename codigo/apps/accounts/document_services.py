
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .models import Company, DocumentSequence


# ============================================================
# PREFIJOS DOCUMENTALES PREDETERMINADOS
# ============================================================

DEFAULT_DOCUMENT_PREFIXES = {
    "sales_quote": "PRE-",
    "sales_order": "PED-",
    "sales_delivery": "ALB-",
    "sales_invoice": "FAC-",
    "purchase_quote": "PC-",
    "purchase_order": "PEDC-",
    "purchase_receipt": "REC-",
    "purchase_bill": "FC-",
}


# ============================================================
# OBTENER EL EJERCICIO FISCAL DE UNA FECHA
# ============================================================

def get_document_fiscal_year(company, document_date):
    """
    Devuelve el año de inicio del ejercicio fiscal.

    Ejemplo:
        Inicio fiscal en enero:
            15/03/2026 -> 2026

        Inicio fiscal en julio:
            15/03/2026 -> 2025
            15/09/2026 -> 2026
    """

    if company is None or company.pk is None:
        raise ValidationError(
            "Debes indicar una empresa guardada."
        )

    if document_date is None:
        raise ValidationError(
            "Debes indicar la fecha del documento."
        )

    start_month = company.fiscal_year_start_month

    if document_date.month < start_month:
        return document_date.year - 1

    return document_date.year


# ============================================================
# INICIALIZAR LAS SECUENCIAS DE UNA EMPRESA
# ============================================================

@transaction.atomic
def initialize_document_sequences(company):
    """
    Crea las ocho secuencias documentales de una empresa.

    La secuencia con year=0 contiene la configuración general
    de cada tipo documental.

    No sobrescribe configuraciones que ya existan.
    No reactiva secuencias ni reinicia contadores.
    """

    if company is None or company.pk is None:
        raise ValidationError(
            "La empresa debe estar guardada antes de "
            "inicializar sus secuencias documentales."
        )

    company = (
        Company.objects
        .select_for_update()
        .get(pk=company.pk)
    )

    if not company.active:
        raise ValidationError(
            "No se pueden inicializar secuencias "
            "para una empresa inactiva."
        )

    created_sequences = []
    existing_sequences = []

    for document_type, prefix in DEFAULT_DOCUMENT_PREFIXES.items():

        sequence, created = DocumentSequence.objects.get_or_create(
            company=company,
            document_type=document_type,
            year=0,
            defaults={
                "prefix": prefix,
                "next_number": 1,
                "padding": 6,
                "reset_yearly": False,
            },
        )

        if created:
            created_sequences.append(document_type)
        else:
            existing_sequences.append(document_type)

    return {
        "company_id": company.pk,
        "company_name": company.name,
        "created_sequences": created_sequences,
        "existing_sequences": existing_sequences,
        "total_sequences": len(DEFAULT_DOCUMENT_PREFIXES),
    }


# ============================================================
# ASIGNAR EL SIGUIENTE NÚMERO DOCUMENTAL
# ============================================================

@transaction.atomic
def get_next_document_number(
    company,
    document_type,
    document_date=None,
):
    """
    Reserva y devuelve el siguiente número documental.

    La configuración general se almacena en la secuencia
    year=0.

    Cuando reset_yearly=True, se utiliza una secuencia
    independiente para cada ejercicio fiscal.

    Ejemplos:
        FAC-000001
        FAC-2026-000001

    IMPORTANTE:
        Lo recomendable es llamar a este servicio desde
        la misma transacción que crea el documento.
    """

    if company is None or company.pk is None:
        raise ValidationError(
            "Debes indicar una empresa guardada."
        )

    valid_types = dict(DocumentSequence.DOCUMENT_TYPES)

    if document_type not in valid_types:
        raise ValidationError(
            "El tipo de documento indicado no es válido."
        )

    if document_date is None:
        document_date = timezone.localdate()

    # Bloqueamos la empresa para serializar la asignación
    # de números de todos sus tipos documentales.
    company = (
        Company.objects
        .select_for_update()
        .get(pk=company.pk)
    )

    if not company.active:
        raise ValidationError(
            "No se pueden numerar documentos de una empresa inactiva."
        )

    # Recuperamos o creamos la configuración general.
    base_sequence, _ = DocumentSequence.objects.get_or_create(
        company=company,
        document_type=document_type,
        year=0,
        defaults={
            "prefix": DEFAULT_DOCUMENT_PREFIXES[document_type],
            "next_number": 1,
            "padding": 6,
            "reset_yearly": False,
        },
    )

    base_sequence = (
        DocumentSequence.objects
        .select_for_update()
        .get(pk=base_sequence.pk)
    )

    if base_sequence.next_number < 1:
        raise ValidationError(
            "El contador documental debe ser mayor que cero."
        )

    if base_sequence.padding < 1:
        raise ValidationError(
            "La longitud del número documental debe ser mayor que cero."
        )

    # --------------------------------------------------------
    # SELECCIONAR EL CONTADOR CORRESPONDIENTE
    # --------------------------------------------------------

    if base_sequence.reset_yearly:

        fiscal_year = get_document_fiscal_year(
            company,
            document_date,
        )

        if fiscal_year < 1:
            raise ValidationError(
                "El ejercicio fiscal calculado no es válido."
            )

        sequence, _ = DocumentSequence.objects.get_or_create(
            company=company,
            document_type=document_type,
            year=fiscal_year,
            defaults={
                "prefix": base_sequence.prefix,
                "next_number": 1,
                "padding": base_sequence.padding,
                "reset_yearly": True,
            },
        )

        sequence = (
            DocumentSequence.objects
            .select_for_update()
            .get(pk=sequence.pk)
        )

        if sequence.next_number < 1:
            raise ValidationError(
                "El contador documental debe ser mayor que cero."
            )

        if sequence.padding < 1:
            raise ValidationError(
                "La longitud del número documental debe ser mayor que cero."
            )

        number_value = sequence.next_number

        formatted_number = (
            f"{sequence.prefix}"
            f"{fiscal_year}-"
            f"{number_value:0{sequence.padding}d}"
        )

    else:

        sequence = base_sequence
        number_value = sequence.next_number

        formatted_number = (
            f"{sequence.prefix}"
            f"{number_value:0{sequence.padding}d}"
        )

    # --------------------------------------------------------
    # INCREMENTAR EL CONTADOR
    # --------------------------------------------------------

    sequence.next_number += 1

    sequence.save(update_fields=[
        "next_number",
        "updated_at",
    ])

    return formatted_number
