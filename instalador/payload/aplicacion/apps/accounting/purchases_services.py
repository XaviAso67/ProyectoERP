
import calendar
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.purchases.models import PurchaseDocument, PurchaseDueDate

from .models import Account, Journal, JournalEntry
from .services import create_journal_entry, post_journal_entry


ZERO = Decimal("0.00")
CENT = Decimal("0.01")

PURCHASES_JOURNAL_CODE = "COM"
SUPPLIER_ACCOUNT_CODE = "4000"
PURCHASE_ACCOUNT_CODE = "600"
VAT_ACCOUNT_CODE = "472"


def _get_account(company, code):
    account = Account.objects.filter(
        company=company,
        code=code,
        active=True,
        is_group=False,
    ).first()

    if account is None:
        raise ValidationError(
            f"No existe la cuenta contable activa {code} "
            "en la empresa."
        )

    return account


def _money(value):
    return Decimal(value or ZERO).quantize(
        CENT,
        rounding=ROUND_HALF_UP,
    )


# ============================================================
# CÁLCULO DE FECHAS DE VENCIMIENTO
# ============================================================

def _fixed_day_date(invoice_date, fixed_day):
    """
    Calcula la siguiente fecha correspondiente al día fijo.

    Si el día fijo ya ha pasado en el mes de la factura,
    utiliza el mes siguiente.

    Si el mes no tiene ese día, utiliza su último día.
    """

    year = invoice_date.year
    month = invoice_date.month

    if fixed_day < invoice_date.day:
        if month == 12:
            year += 1
            month = 1
        else:
            month += 1

    last_day = calendar.monthrange(year, month)[1]
    day = min(fixed_day, last_day)

    return invoice_date.replace(
        year=year,
        month=month,
        day=day,
    )


def _calculate_due_date(invoice_date, payment_term_line):
    """
    Calcula la fecha de vencimiento según la línea
    de condición de pago.
    """

    calculation_type = payment_term_line.calculation_type

    if calculation_type == "invoice_date":
        return invoice_date + timedelta(
            days=payment_term_line.days_after
        )

    if calculation_type == "end_of_month":
        last_day = calendar.monthrange(
            invoice_date.year,
            invoice_date.month,
        )[1]

        end_of_month = invoice_date.replace(day=last_day)

        return end_of_month + timedelta(
            days=payment_term_line.days_after
        )

    if calculation_type == "fixed_day":
        return _fixed_day_date(
            invoice_date,
            payment_term_line.fixed_day,
        )

    raise ValidationError(
        "La condición de pago contiene un tipo "
        "de cálculo de vencimiento no válido."
    )


# ============================================================
# GENERACIÓN DE VENCIMIENTOS
# ============================================================

def _generate_due_dates_from_payment_term(bill):
    """
    Genera los vencimientos de una factura de compra
    según su condición de pago.

    Los importes se calculan sobre el total de la factura,
    IVA incluido.
    """

    payment_term = bill.payment_term

    if payment_term is None:
        raise ValidationError(
            "No se ha indicado una condición de pago."
        )

    if payment_term.company_id != bill.company_id:
        raise ValidationError(
            "La condición de pago pertenece a otra empresa."
        )

    if not payment_term.active:
        raise ValidationError(
            "La condición de pago está inactiva."
        )

    term_lines = list(
        payment_term.lines.all().order_by("sequence", "id")
    )

    if not term_lines:
        raise ValidationError(
            "La condición de pago no tiene vencimientos configurados."
        )

    for term_line in term_lines:
        term_line.full_clean()

    total = _money(bill.total)

    if total <= ZERO:
        raise ValidationError(
            "El total de la factura debe ser mayor que cero."
        )

    percentage_lines = [
        line for line in term_lines
        if line.percentage is not None
    ]

    fixed_lines = [
        line for line in term_lines
        if line.fixed_amount is not None
    ]

    if percentage_lines and fixed_lines:
        raise ValidationError(
            "La condición de pago no puede mezclar "
            "porcentajes e importes fijos."
        )

    if percentage_lines:
        percentage_total = sum(
            (
                Decimal(line.percentage)
                for line in percentage_lines
            ),
            ZERO,
        )

        if percentage_total != Decimal("100.00"):
            raise ValidationError(
                "Los porcentajes de la condición de pago "
                "deben sumar exactamente el 100 %."
            )

    if fixed_lines:
        fixed_total = _money(
            sum(
                (
                    Decimal(line.fixed_amount)
                    for line in fixed_lines
                ),
                ZERO,
            )
        )

        if fixed_total != total:
            raise ValidationError(
                "La suma de los importes fijos de la condición "
                "de pago debe coincidir con el total de la factura."
            )

    amounts = []
    accumulated = ZERO

    for index, term_line in enumerate(term_lines):

        if index == len(term_lines) - 1:
            # El último vencimiento absorbe cualquier diferencia
            # de redondeo para cuadrar exactamente con la factura.
            amount = _money(total - accumulated)

        elif term_line.percentage is not None:
            amount = _money(
                total
                * Decimal(term_line.percentage)
                / Decimal("100")
            )

        else:
            amount = _money(term_line.fixed_amount)

        if amount <= ZERO:
            raise ValidationError(
                "La condición de pago genera un vencimiento "
                "con importe cero o negativo."
            )

        amounts.append(amount)
        accumulated += amount

    for index, term_line in enumerate(term_lines):

        due_date = _calculate_due_date(
            bill.document_date,
            term_line,
        )

        PurchaseDueDate.objects.create(
            company=bill.company,
            invoice=bill,
            installment_number=index + 1,
            due_date=due_date,
            amount=amounts[index],
            amount_paid=ZERO,
        )


def _prepare_purchase_bill_due_dates(bill):
    """
    Prepara y valida los vencimientos de una factura
    antes de contabilizarla.

    Si tiene condición de pago, genera sus vencimientos.
    Si no tiene condición, genera un único vencimiento.
    """

    existing_due_dates = list(
        bill.due_dates.all().order_by(
            "installment_number",
            "id",
        )
    )

    if not existing_due_dates:

        if bill.payment_term_id:
            _generate_due_dates_from_payment_term(bill)

        else:
            # Compatibilidad con el plazo de pago tradicional.
            due_date = bill.due_date

            if due_date is None:
                due_date = (
                    bill.document_date
                    + timedelta(days=bill.payment_term_days)
                )

            PurchaseDueDate.objects.create(
                company=bill.company,
                invoice=bill,
                installment_number=1,
                due_date=due_date,
                amount=_money(bill.total),
                amount_paid=ZERO,
            )

        existing_due_dates = list(
            bill.due_dates.all().order_by(
                "installment_number",
                "id",
            )
        )

    if not existing_due_dates:
        raise ValidationError(
            "No se han podido generar los vencimientos "
            "de la factura de compra."
        )

    calculated_total = ZERO

    for due_date in existing_due_dates:

        if due_date.company_id != bill.company_id:
            raise ValidationError(
                "Un vencimiento pertenece a otra empresa."
            )

        if due_date.invoice_id != bill.pk:
            raise ValidationError(
                "Se ha encontrado un vencimiento asociado "
                "a otra factura."
            )

        if due_date.amount <= ZERO:
            raise ValidationError(
                "Todos los vencimientos deben tener "
                "un importe mayor que cero."
            )

        if due_date.amount_paid < ZERO:
            raise ValidationError(
                "El importe pagado de un vencimiento "
                "no puede ser negativo."
            )

        if due_date.amount_paid > due_date.amount:
            raise ValidationError(
                "El importe pagado no puede superar "
                "el importe del vencimiento."
            )

        if due_date.amount_paid != ZERO:
            raise ValidationError(
                "No se puede contabilizar una factura "
                "que ya tenga vencimientos con importes pagados."
            )

        calculated_total += due_date.amount

    if _money(calculated_total) != _money(bill.total):
        raise ValidationError(
            "La suma de los vencimientos no coincide "
            "con el total de la factura."
        )

    earliest_due_date = min(
        item.due_date for item in existing_due_dates
    )

    update_fields = []

    if bill.due_date != earliest_due_date:
        bill.due_date = earliest_due_date
        update_fields.append("due_date")

    if bill.payment_term_id and not bill.payment_term_name:
        bill.payment_term_name = bill.payment_term.name
        update_fields.append("payment_term_name")

    if update_fields:
        update_fields.append("updated_at")
        bill.save(update_fields=update_fields)


# ============================================================
# CONTABILIZACIÓN DE FACTURAS DE COMPRA
# ============================================================

@transaction.atomic
def post_purchase_bill(company, bill):
    """
    Contabiliza una factura de compra en borrador.

    Genera un asiento en el diario COM:
      Debe: 600 Compras, por cada base imponible agrupada por IVA.
      Debe: 472 IVA soportado, por cada cuota de IVA agrupada.
      Haber: 4000 Proveedores, por el total de la factura.

    También genera y valida los vencimientos de pago.

    La creación de los vencimientos, del asiento y el cambio
    de estado de la factura se realizan en una única transacción.
    """

    if company is None or company.pk is None:
        raise ValidationError("Debes indicar una empresa válida.")

    if not company.active:
        raise ValidationError("La empresa está inactiva.")

    bill_id = getattr(bill, "pk", bill)

    try:
        bill = (
            PurchaseDocument.objects
            .select_for_update()
            .select_related("company", "supplier", "payment_term")
            .get(pk=bill_id, company=company)
        )
    except (PurchaseDocument.DoesNotExist, TypeError, ValueError):
        raise ValidationError(
            "La factura de compra no existe en la empresa indicada."
        )

    if bill.document_type != "bill":
        raise ValidationError(
            "Solo se pueden contabilizar facturas de compra."
        )

    if bill.status != "draft":
        raise ValidationError(
            "La factura de compra debe estar en borrador "
            "y pendiente de contabilización."
        )

    if bill.supplier.company_id != company.pk:
        raise ValidationError(
            "El proveedor no pertenece a la empresa indicada."
        )

    if bill.supplier.contact_type not in {"supplier", "both"}:
        raise ValidationError(
            "El contacto de la factura no es un proveedor válido."
        )

    existing_entry = JournalEntry.objects.filter(
        company=company,
        source_type="purchase_bill",
        source_id=bill.pk,
    ).first()

    if existing_entry is not None:
        raise ValidationError(
            "Esta factura ya tiene un asiento contable asociado."
        )

    lines = list(
        bill.lines.all().order_by("position", "id")
    )

    if not lines:
        raise ValidationError(
            "No se puede contabilizar una factura sin líneas."
        )

    journal = Journal.objects.filter(
        company=company,
        code=PURCHASES_JOURNAL_CODE,
        active=True,
    ).first()

    if journal is None:
        raise ValidationError(
            "No existe un diario de compras activo con código COM."
        )

    supplier_account = _get_account(
        company,
        SUPPLIER_ACCOUNT_CODE,
    )
    purchase_account = _get_account(
        company,
        PURCHASE_ACCOUNT_CODE,
    )
    vat_account = _get_account(
        company,
        VAT_ACCOUNT_CODE,
    )

    # Agrupar bases y cuotas por porcentaje de IVA.
    bases_by_vat = defaultdict(lambda: ZERO)
    taxes_by_vat = defaultdict(lambda: ZERO)

    for line in lines:
        vat_rate = Decimal(str(line.vat_rate))
        net = _money(line.net_total)
        tax = _money(line.tax_total)

        if net < ZERO or tax < ZERO:
            raise ValidationError(
                "La factura contiene importes negativos."
            )

        bases_by_vat[vat_rate] += net
        taxes_by_vat[vat_rate] += tax

    bases_by_vat = {
        rate: _money(amount)
        for rate, amount in bases_by_vat.items()
    }
    taxes_by_vat = {
        rate: _money(amount)
        for rate, amount in taxes_by_vat.items()
    }

    calculated_net = _money(sum(bases_by_vat.values(), ZERO))
    calculated_tax = _money(sum(taxes_by_vat.values(), ZERO))
    calculated_total = _money(calculated_net + calculated_tax)

    document_net = _money(bill.net_total)
    document_tax = _money(bill.tax_total)
    document_total = _money(bill.total)

    if calculated_net != document_net:
        raise ValidationError(
            "La suma de las bases de las líneas no coincide "
            "con la base imponible de la factura."
        )

    if calculated_tax != document_tax:
        raise ValidationError(
            "La suma del IVA de las líneas no coincide "
            "con el IVA total de la factura."
        )

    if calculated_total != document_total:
        raise ValidationError(
            "El total de las líneas no coincide "
            "con el total de la factura."
        )

    if document_total <= ZERO:
        raise ValidationError(
            "El total de la factura debe ser mayor que cero."
        )

    # Generar y validar vencimientos antes de contabilizar.
    _prepare_purchase_bill_due_dates(bill)

    accounting_lines = []

    for vat_rate in sorted(bases_by_vat):
        base = bases_by_vat[vat_rate]

        if base > ZERO:
            accounting_lines.append({
                "account": purchase_account,
                "description": (
                    f"Compras - IVA {vat_rate}% - "
                    f"Factura {bill.number}"
                )[:255],
                "debit": base,
                "credit": ZERO,
            })

    for vat_rate in sorted(taxes_by_vat):
        tax = taxes_by_vat[vat_rate]

        if tax > ZERO:
            accounting_lines.append({
                "account": vat_account,
                "description": (
                    f"IVA soportado {vat_rate}% - "
                    f"Factura {bill.number}"
                )[:255],
                "debit": tax,
                "credit": ZERO,
            })

    accounting_lines.append({
        "account": supplier_account,
        "description": (
            f"Proveedor {bill.contact_name} - "
            f"Factura {bill.number}"
        )[:255],
        "debit": ZERO,
        "credit": document_total,
    })

    entry = create_journal_entry(
        company=company,
        journal=journal,
        entry_date=bill.document_date,
        description=(
            f"Contabilización factura de compra {bill.number}"
        ),
        external_reference=bill.number,
        source_type="purchase_bill",
        source_id=bill.pk,
        lines=accounting_lines,
    )

    entry = post_journal_entry(entry)

    bill.status = "posted"
    bill.save(update_fields=[
        "status",
        "updated_at",
    ])

    return entry
