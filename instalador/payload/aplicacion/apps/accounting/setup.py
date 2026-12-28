
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .models import AccountingSequence, Journal
from .services import get_fiscal_year


# ============================================================
# DIARIOS CONTABLES PREDETERMINADOS
# ============================================================

DEFAULT_JOURNALS = [
    {
        "code": "GEN",
        "name": "Diario general",
        "journal_type": "general",
    },
    {
        "code": "VEN",
        "name": "Diario de ventas",
        "journal_type": "sales",
    },
    {
        "code": "COM",
        "name": "Diario de compras",
        "journal_type": "purchases",
    },
    {
        "code": "BAN",
        "name": "Diario de bancos",
        "journal_type": "bank",
    },
    {
        "code": "CAJ",
        "name": "Diario de caja",
        "journal_type": "cash",
    },
    {
        "code": "NOM",
        "name": "Diario de nóminas",
        "journal_type": "payroll",
    },
    {
        "code": "CIE",
        "name": "Diario de regularización y cierre",
        "journal_type": "closing",
    },
]


# ============================================================
# INICIALIZACIÓN CONTABLE DE UNA EMPRESA
# ============================================================

@transaction.atomic
def initialize_accounting(company):
    """
    Inicializa los diarios y las secuencias contables
    de una empresa.

    Características:
    - Cada empresa tiene sus propios diarios.
    - Cada diario tiene su propia secuencia.
    - La secuencia se crea para el ejercicio fiscal actual.
    - No duplica registros si se ejecuta varias veces.
    - No sobrescribe configuraciones existentes.
    - No reactiva diarios o secuencias desactivados.
    """

    if company is None or company.pk is None:
        raise ValidationError(
            "La empresa debe estar guardada antes de inicializar "
            "su contabilidad."
        )

    # Bloqueamos la empresa para evitar inicializaciones
    # simultáneas sobre la misma empresa.
    company = (
        company.__class__.objects
        .select_for_update()
        .get(pk=company.pk)
    )

    if not company.active:
        raise ValidationError(
            "No se puede inicializar la contabilidad "
            "de una empresa inactiva."
        )

    current_date = timezone.localdate()
    fiscal_year = get_fiscal_year(company, current_date)

    created_journals = []
    existing_journals = []

    created_sequences = []
    existing_sequences = []

    skipped_sequences = []

    for journal_data in DEFAULT_JOURNALS:

        # ----------------------------------------------------
        # CREAR O RECUPERAR DIARIO
        # ----------------------------------------------------

        journal, journal_created = Journal.objects.get_or_create(
            company=company,
            code=journal_data["code"],
            defaults={
                "name": journal_data["name"],
                "journal_type": journal_data["journal_type"],
                "active": True,
            },
        )

        if journal_created:
            created_journals.append(journal.code)
        else:
            existing_journals.append(journal.code)

        # No crear nuevas secuencias para diarios desactivados.
        # Tampoco modificar sus secuencias existentes.
        if not journal.active:
            skipped_sequences.append(journal.code)
            continue

        # ----------------------------------------------------
        # CREAR O RECUPERAR SECUENCIA
        # ----------------------------------------------------

        sequence, sequence_created = (
            AccountingSequence.objects.get_or_create(
                company=company,
                journal=journal,
                year=fiscal_year,
                defaults={
                    "prefix": journal.code,
                    "next_number": 1,
                    "padding": 6,
                    "active": True,
                },
            )
        )

        if sequence_created:
            created_sequences.append(journal.code)
        else:
            existing_sequences.append(journal.code)

    return {
        "company_id": company.pk,
        "company_name": company.name,
        "fiscal_year": fiscal_year,
        "created_journals": created_journals,
        "existing_journals": existing_journals,
        "created_sequences": created_sequences,
        "existing_sequences": existing_sequences,
        "skipped_sequences": skipped_sequences,
        "total_journals": len(DEFAULT_JOURNALS),
    }
