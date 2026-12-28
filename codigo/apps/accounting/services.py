
import uuid
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.contacts.models import Contact

from .models import (
    Account,
    AccountingSequence,
    Journal,
    JournalEntry,
    JournalLine,
)


# ============================================================
# EJERCICIO FISCAL
# ============================================================

def get_fiscal_year(company, entry_date):
    """
    Calcula el ejercicio fiscal según el mes de inicio
    configurado en la empresa.
    """

    start_month = company.fiscal_year_start_month

    if not 1 <= start_month <= 12:
        raise ValidationError(
            "El mes de inicio del ejercicio fiscal no es válido."
        )

    if entry_date.month >= start_month:
        return entry_date.year

    return entry_date.year - 1


# ============================================================
# NUMERACIÓN DE ASIENTOS
# ============================================================

@transaction.atomic
def get_next_entry_number(company, journal, entry_date):
    """
    Reserva el siguiente número de asiento.

    La numeración es independiente por empresa, diario
    y ejercicio fiscal.
    """

    if not company.active:
        raise ValidationError(
            "No se pueden generar asientos para una empresa inactiva."
        )

    if journal.company_id != company.id:
        raise ValidationError(
            "El diario no pertenece a la empresa indicada."
        )

    if not journal.active:
        raise ValidationError(
            "No se pueden generar asientos con un diario inactivo."
        )

    fiscal_year = get_fiscal_year(company, entry_date)

    sequence, created = AccountingSequence.objects.get_or_create(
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

    sequence = (
        AccountingSequence.objects
        .select_for_update()
        .get(pk=sequence.pk)
    )

    if not sequence.active:
        raise ValidationError(
            "La secuencia contable está desactivada."
        )

    if sequence.next_number < 1:
        raise ValidationError(
            "El siguiente número de la secuencia debe ser positivo."
        )

    if sequence.padding < 1:
        raise ValidationError(
            "La longitud de numeración debe ser como mínimo 1."
        )

    prefix = sequence.prefix or journal.code

    number = (
        f"{prefix}/"
        f"{fiscal_year}/"
        f"{sequence.next_number:0{sequence.padding}d}"
    )

    sequence.next_number += 1
    sequence.save(
        update_fields=["next_number", "updated_at"]
    )

    return number


# ============================================================
# VALIDACIÓN DE IMPORTES
# ============================================================

def _decimal_amount(value, field_name):
    """
    Convierte y valida un importe monetario con dos decimales.
    """

    try:
        amount = Decimal(str(value if value is not None else "0"))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError(
            f"El importe de {field_name} no es válido."
        )

    if not amount.is_finite():
        raise ValidationError(
            f"El importe de {field_name} no es válido."
        )

    if amount < 0:
        raise ValidationError(
            f"El importe de {field_name} no puede ser negativo."
        )

    if amount != amount.quantize(Decimal("0.01")):
        raise ValidationError(
            f"El importe de {field_name} no puede tener más de dos decimales."
        )

    if amount >= Decimal("1000000000000"):
        raise ValidationError(
            f"El importe de {field_name} supera el máximo permitido."
        )

    return amount


# ============================================================
# VALIDACIÓN DE EMPRESA Y DIARIO
# ============================================================

def _validate_company_and_journal(company, journal):
    if not company.active:
        raise ValidationError(
            "La empresa está inactiva."
        )

    if journal.company_id != company.id:
        raise ValidationError(
            "El diario no pertenece a la empresa indicada."
        )

    if not journal.active:
        raise ValidationError(
            "El diario está inactivo."
        )


# ============================================================
# VALIDACIÓN DEL CONTACTO AUXILIAR
# ============================================================

def _get_contact(company, contact_value, position):
    """
    Obtiene el contacto auxiliar de una línea.

    Admite una instancia de Contact o su identificador.
    El contacto debe pertenecer a la misma empresa.

    No exige que esté activo, para permitir contabilizar
    documentos históricos de contactos posteriormente inactivos.
    """

    if contact_value is None or contact_value == "":
        return None

    try:
        if isinstance(contact_value, Contact):
            contact_id = contact_value.pk
        else:
            contact_id = contact_value

        contact = Contact.objects.get(
            pk=contact_id,
            company=company,
        )

    except (Contact.DoesNotExist, TypeError, ValueError):
        raise ValidationError(
            f"El contacto de la línea {position + 1} "
            "no existe o pertenece a otra empresa."
        )

    return contact


# ============================================================
# PREPARACIÓN DE LÍNEAS
# ============================================================

def _prepare_lines(company, lines):
    """
    Comprueba las líneas recibidas y prepara sus importes.

    Cada línea debe contener:
    account, debit, credit y opcionalmente description
    y contact.
    """

    if not lines:
        raise ValidationError(
            "El asiento debe contener líneas contables."
        )

    prepared = []

    for position, item in enumerate(lines):
        account_value = item.get("account")

        if account_value is None:
            raise ValidationError(
                f"Falta la cuenta contable en la línea {position + 1}."
            )

        try:
            if isinstance(account_value, Account):
                account = Account.objects.get(
                    pk=account_value.pk,
                    company=company,
                )
            else:
                account = Account.objects.get(
                    pk=account_value,
                    company=company,
                )

        except (Account.DoesNotExist, TypeError, ValueError):
            raise ValidationError(
                f"La cuenta de la línea {position + 1} "
                "no existe o pertenece a otra empresa."
            )

        if not account.active:
            raise ValidationError(
                f"La cuenta {account.code} está inactiva."
            )

        if account.is_group:
            raise ValidationError(
                f"La cuenta {account.code} es una cuenta de grupo "
                "y no admite apuntes."
            )

        contact = _get_contact(
            company,
            item.get("contact"),
            position,
        )

        debit = _decimal_amount(
            item.get("debit", 0),
            "debe",
        )

        credit = _decimal_amount(
            item.get("credit", 0),
            "haber",
        )

        if debit == 0 and credit == 0:
            raise ValidationError(
                f"La línea {position + 1} no tiene importe."
            )

        if debit > 0 and credit > 0:
            raise ValidationError(
                f"La línea {position + 1} no puede tener "
                "importe simultáneo en el debe y el haber."
            )

        prepared.append({
            "account": account,
            "contact": contact,
            "description": str(item.get("description", ""))[:255],
            "debit": debit,
            "credit": credit,
            "position": position,
        })

    return prepared


# ============================================================
# CREAR ASIENTO EN BORRADOR
# ============================================================

@transaction.atomic
def create_journal_entry(
    company,
    journal,
    entry_date,
    description,
    lines,
    external_reference="",
    source_type="",
    source_id=None,
):
    """
    Crea un asiento en borrador.

    Los borradores utilizan un identificador temporal.
    El número contable definitivo se asigna al contabilizar.
    """

    _validate_company_and_journal(company, journal)

    if not description or not description.strip():
        raise ValidationError(
            "El asiento debe tener una descripción."
        )

    prepared_lines = _prepare_lines(company, lines)

    total_debit = sum(
        (line["debit"] for line in prepared_lines),
        Decimal("0.00"),
    )

    total_credit = sum(
        (line["credit"] for line in prepared_lines),
        Decimal("0.00"),
    )

    temporary_number = f"TMP-{uuid.uuid4().hex}"

    entry = JournalEntry.objects.create(
        company=company,
        journal_record=journal,
        journal=journal.code,
        number=temporary_number,
        entry_date=entry_date,
        description=description.strip(),
        external_reference=external_reference,
        source_type=source_type,
        source_id=source_id,
        total_debit=total_debit,
        total_credit=total_credit,
        posted=False,
    )

    JournalLine.objects.bulk_create([
        JournalLine(
            entry=entry,
            account=line["account"],
            contact=line["contact"],
            description=line["description"],
            debit=line["debit"],
            credit=line["credit"],
            position=line["position"],
        )
        for line in prepared_lines
    ])

    return entry


# ============================================================
# MODIFICAR ASIENTO EN BORRADOR
# ============================================================

@transaction.atomic
def update_journal_entry(
    entry,
    entry_date,
    description,
    lines,
    external_reference="",
):
    """
    Sustituye los datos y las líneas de un asiento en borrador.

    No permite modificar asientos contabilizados.
    """

    entry = (
        JournalEntry.objects
        .select_for_update()
        .select_related("company", "journal_record")
        .get(pk=entry.pk)
    )

    if entry.posted:
        raise ValidationError(
            "No se puede modificar un asiento contabilizado."
        )

    if entry.journal_record is None:
        raise ValidationError(
            "El asiento no tiene un diario asignado."
        )

    _validate_company_and_journal(
        entry.company,
        entry.journal_record,
    )

    if not description or not description.strip():
        raise ValidationError(
            "El asiento debe tener una descripción."
        )

    prepared_lines = _prepare_lines(
        entry.company,
        lines,
    )

    total_debit = sum(
        (line["debit"] for line in prepared_lines),
        Decimal("0.00"),
    )

    total_credit = sum(
        (line["credit"] for line in prepared_lines),
        Decimal("0.00"),
    )

    entry.entry_date = entry_date
    entry.description = description.strip()
    entry.external_reference = external_reference
    entry.total_debit = total_debit
    entry.total_credit = total_credit

    entry.save(update_fields=[
        "entry_date",
        "description",
        "external_reference",
        "total_debit",
        "total_credit",
        "updated_at",
    ])

    entry.lines.all().delete()

    JournalLine.objects.bulk_create([
        JournalLine(
            entry=entry,
            account=line["account"],
            contact=line["contact"],
            description=line["description"],
            debit=line["debit"],
            credit=line["credit"],
            position=line["position"],
        )
        for line in prepared_lines
    ])

    return entry


# ============================================================
# CONTABILIZAR ASIENTO
# ============================================================

@transaction.atomic
def post_journal_entry(entry):
    """
    Comprueba y contabiliza un asiento.

    Asigna el número definitivo y bloquea modificaciones
    posteriores a través de los servicios.
    """

    entry = (
        JournalEntry.objects
        .select_for_update()
        .select_related("company", "journal_record")
        .get(pk=entry.pk)
    )

    if entry.posted:
        raise ValidationError(
            "El asiento ya está contabilizado."
        )

    if entry.journal_record is None:
        raise ValidationError(
            "El asiento no tiene un diario asignado."
        )

    company = entry.company
    journal = entry.journal_record

    _validate_company_and_journal(
        company,
        journal,
    )

    lines = list(
        entry.lines
        .select_related("account", "contact")
        .order_by("position", "id")
    )

    if len(lines) < 2:
        raise ValidationError(
            "Un asiento contable debe tener al menos dos líneas."
        )

    total_debit = Decimal("0.00")
    total_credit = Decimal("0.00")

    for line in lines:
        if line.account.company_id != company.id:
            raise ValidationError(
                f"La cuenta {line.account.code} pertenece "
                "a otra empresa."
            )

        if not line.account.active:
            raise ValidationError(
                f"La cuenta {line.account.code} está inactiva."
            )

        if line.account.is_group:
            raise ValidationError(
                f"La cuenta {line.account.code} no admite apuntes."
            )

        if (
            line.contact_id is not None
            and line.contact.company_id != company.id
        ):
            raise ValidationError(
                "El contacto de una línea pertenece a otra empresa."
            )

        debit = _decimal_amount(line.debit, "debe")
        credit = _decimal_amount(line.credit, "haber")

        if debit == 0 and credit == 0:
            raise ValidationError(
                "El asiento contiene una línea sin importe."
            )

        if debit > 0 and credit > 0:
            raise ValidationError(
                "Una línea no puede tener importe simultáneo "
                "en el debe y el haber."
            )

        total_debit += debit
        total_credit += credit

    if total_debit <= 0 or total_credit <= 0:
        raise ValidationError(
            "El asiento debe tener importes tanto en el debe "
            "como en el haber."
        )

    if total_debit != total_credit:
        raise ValidationError(
            f"El asiento no está cuadrado. "
            f"Debe: {total_debit:.2f} €. "
            f"Haber: {total_credit:.2f} €."
        )

    number = get_next_entry_number(
        company,
        journal,
        entry.entry_date,
    )

    entry.number = number
    entry.journal = journal.code
    entry.total_debit = total_debit
    entry.total_credit = total_credit
    entry.posted = True

    entry.save(update_fields=[
        "number",
        "journal",
        "total_debit",
        "total_credit",
        "posted",
        "updated_at",
    ])

    return entry


# ============================================================
# ELIMINAR BORRADOR
# ============================================================

@transaction.atomic
def delete_draft_journal_entry(entry):
    """
    Elimina un asiento en borrador y sus líneas.

    No permite eliminar asientos contabilizados.
    """

    entry = (
        JournalEntry.objects
        .select_for_update()
        .get(pk=entry.pk)
    )

    if entry.posted:
        raise ValidationError(
            "No se puede eliminar un asiento contabilizado."
        )

    entry.lines.all().delete()
    entry.delete()



# ============================================================
# REVERTIR ASIENTO CONTABILIZADO
# ============================================================

@transaction.atomic
def reverse_journal_entry(entry, reversal_date, description=None):
    """
    Crea y contabiliza un asiento inverso al original.

    - Solo permite revertir asientos manuales.
    - El asiento original permanece intacto.
    - Intercambia Debe y Haber de todas las líneas.
    - Conserva cuentas, contactos y descripciones.
    - Impide revertir dos veces el mismo asiento.
    - No permite revertir un asiento que ya sea una reversión.
    """

    original = (
        JournalEntry.objects
        .select_for_update()
        .select_related("company", "journal_record")
        .get(pk=entry.pk)
    )

    if not original.posted:
        raise ValidationError(
            "Solo se pueden revertir asientos contabilizados."
        )

    if original.source_type == "journal_entry_reversal":
        raise ValidationError(
            "No se puede revertir un asiento de reversión."
        )

    # Protección adicional: solo se permiten asientos manuales.
    if original.source_type or original.source_id is not None:
        raise ValidationError(
            "Solo se pueden revertir asientos manuales. "
            "Los asientos vinculados a documentos deben revertirse "
            "desde su módulo correspondiente."
        )

    if original.journal_record is None:
        raise ValidationError(
            "El asiento original no tiene un diario asignado."
        )

    if JournalEntry.objects.filter(
        company=original.company,
        source_type="journal_entry_reversal",
        source_id=original.pk,
    ).exists():
        raise ValidationError(
            "Este asiento ya tiene una reversión."
        )

    original_lines = list(
        original.lines
        .select_related("account", "contact")
        .order_by("position", "id")
    )

    if len(original_lines) < 2:
        raise ValidationError(
            "El asiento original no contiene suficientes líneas."
        )

    reversal_lines = []

    for line in original_lines:
        reversal_lines.append({
            "account": line.account,
            "contact": line.contact,
            "description": line.description,
            "debit": line.credit,
            "credit": line.debit,
        })

    reversal_description = (
        description.strip()
        if description and description.strip()
        else f"Reversión del asiento {original.number}"
    )

    reversal = create_journal_entry(
        company=original.company,
        journal=original.journal_record,
        entry_date=reversal_date,
        description=reversal_description,
        external_reference=original.number,
        source_type="journal_entry_reversal",
        source_id=original.pk,
        lines=reversal_lines,
    )

    reversal = post_journal_entry(reversal)

    return reversal
