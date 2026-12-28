
import calendar

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.sales.models import SalesDocument, SalesDueDate

from .models import Account, Journal, JournalEntry
from .services import create_journal_entry, post_journal_entry


ZERO = Decimal("0.00")
CENT = Decimal("0.01")

SALES_JOURNAL_CODE = "VEN"
CUSTOMER_ACCOUNT_CODE = "4300"
SALES_ACCOUNT_CODE = "700"
VAT_ACCOUNT_CODE = "477"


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
    Obtiene la primera fecha del día fijo que sea igual
    o posterior a la fecha de factura.

    Si el día no existe en un mes, se utiliza el último
    día de ese mes.
    """

    year = invoice_date.year
    month = invoice_date.month

    last_day = calendar.monthrange(year, month)[1]
    day = min(fixed_day, last_day)

    candidate = invoice_date.replace(day=day)

    if candidate < invoice_date:
        if month == 12:
            year += 1
            month = 1
        else:
            month += 1

        last_day = calendar.monthrange(year, month)[1]
        day = min(fixed_day, last_day)

        candidate = invoice_date.replace(
            year=year,
            month=month,
            day=day,
        )

    return candidate


def _calculate_due_date(invoice_date, term_line):
    """
    Calcula la fecha de vencimiento según la modalidad
    configurada en la línea de la condición de pago.
    """

    calculation_type = term_line.calculation_type

    if calculation_type == "invoice_date":
        return invoice_date + timedelta(
            days=term_line.days_after
        )

    if calculation_type == "end_of_month":
        last_day = calendar.monthrange(
            invoice_date.year,
            invoice_date.month,
        )[1]

        end_of_month = invoice_date.replace(day=last_day)

        return end_of_month + timedelta(
            days=term_line.days_after
        )

    if calculation_type == "fixed_day":
        return _fixed_day_date(
            invoice_date,
            term_line.fixed_day,
        )

    raise ValidationError(
        "La condición de pago contiene una modalidad "
        "de vencimiento desconocida."
    )


# ============================================================
# GENERACIÓN DE VENCIMIENTOS
# ============================================================

def _generate_due_dates_from_payment_term(invoice):
    """
    Genera los vencimientos a partir de la condición de pago.

    Los importes fijos y porcentajes se calculan sobre el total
    de la factura. Si el reparto porcentual suma exactamente
    el 100% y no hay importes fijos, se ajusta el último
    vencimiento porcentual para absorber el redondeo.
    """

    payment_term = invoice.payment_term

    if payment_term is None:
        raise ValidationError(
            "No se ha indicado una condición de pago."
        )

    if payment_term.company_id != invoice.company_id:
        raise ValidationError(
            "La condición de pago pertenece a otra empresa."
        )

    if not payment_term.active:
        raise ValidationError(
            "La condición de pago seleccionada está inactiva."
        )

    term_lines = list(
        payment_term.lines.all().order_by("sequence", "id")
    )

    if not term_lines:
        raise ValidationError(
            "La condición de pago no tiene plazos configurados."
        )

    # Validar cada plazo antes de utilizar sus datos.
    for line in term_lines:
        line.full_clean()

    total = _money(invoice.total)

    if total <= ZERO:
        raise ValidationError(
            "El total de la factura debe ser mayor que cero."
        )

    percentage_total = sum(
        (
            Decimal(str(line.percentage))
            for line in term_lines
            if line.percentage is not None
        ),
        ZERO,
    )

    fixed_total = sum(
        (
            _money(line.fixed_amount)
            for line in term_lines
            if line.fixed_amount is not None
        ),
        ZERO,
    )

    calculated_amounts = []

    for line in term_lines:
        if line.percentage is not None:
            amount = _money(
                total
                * Decimal(str(line.percentage))
                / Decimal("100")
            )

        elif line.fixed_amount is not None:
            amount = _money(line.fixed_amount)

        else:
            raise ValidationError(
                "Una línea de la condición de pago no tiene "
                "porcentaje ni importe fijo."
            )

        calculated_amounts.append(amount)

    # Ajustar el último porcentaje cuando la condición
    # distribuye exactamente el 100% del total.
    if percentage_total == Decimal("100.00") and fixed_total == ZERO:
        percentage_indexes = [
            index
            for index, line in enumerate(term_lines)
            if line.percentage is not None
        ]

        if percentage_indexes:
            last_index = percentage_indexes[-1]

            amount_before_last = sum(
                calculated_amounts[:last_index],
                ZERO,
            )

            amount_after_last = sum(
                calculated_amounts[last_index + 1:],
                ZERO,
            )

            calculated_amounts[last_index] = _money(
                total - amount_before_last - amount_after_last
            )

    calculated_total = _money(
        sum(calculated_amounts, ZERO)
    )

    if calculated_total != total:
        raise ValidationError(
            "Los importes de la condición de pago no suman "
            f"el total de la factura ({total:.2f} €). "
            f"El reparto calculado es {calculated_total:.2f} €."
        )

    created_due_dates = []

    for index, line in enumerate(term_lines):
        due_date = _calculate_due_date(
            invoice.document_date,
            line,
        )

        amount = calculated_amounts[index]

        if amount <= ZERO:
            raise ValidationError(
                "La condición de pago genera un vencimiento "
                "con importe cero o negativo."
            )

        due = SalesDueDate.objects.create(
            company=invoice.company,
            invoice=invoice,
            installment_number=index + 1,
            due_date=due_date,
            amount=amount,
            amount_paid=ZERO,
        )

        created_due_dates.append(due)

    return created_due_dates


# ============================================================
# PREPARACIÓN Y VALIDACIÓN DE VENCIMIENTOS
# ============================================================

def _prepare_invoice_due_dates(invoice):
    """
    Comprueba o genera el calendario de vencimientos.

    Si ya existen vencimientos manuales, no los sustituye.
    Si no existen, utiliza la condición de pago o crea
    un único vencimiento por el total de la factura.

    Comprueba siempre que los vencimientos pertenecen
    a la misma empresa que la factura.
    """

    # Consultamos todos los vencimientos de la factura,
    # no solamente los de la empresa, para detectar
    # posibles inconsistencias de multitenencia.
    due_dates = list(
        SalesDueDate.objects
        .select_for_update()
        .filter(invoice=invoice)
        .order_by("installment_number", "id")
    )

    if not due_dates:
        if invoice.payment_term_id:
            due_dates = _generate_due_dates_from_payment_term(
                invoice
            )

        else:
            if invoice.due_date:
                first_due_date = invoice.due_date
            else:
                first_due_date = (
                    invoice.document_date
                    + timedelta(days=invoice.payment_term_days)
                )

            due_dates = [
                SalesDueDate.objects.create(
                    company=invoice.company,
                    invoice=invoice,
                    installment_number=1,
                    due_date=first_due_date,
                    amount=_money(invoice.total),
                    amount_paid=ZERO,
                )
            ]

    if not due_dates:
        raise ValidationError(
            "La factura debe tener al menos un vencimiento."
        )

    calculated_total = ZERO

    for due in due_dates:
        if due.company_id != invoice.company_id:
            raise ValidationError(
                "Existe un vencimiento perteneciente a otra empresa."
            )

        if due.invoice_id != invoice.pk:
            raise ValidationError(
                "Existe un vencimiento asociado a otra factura."
            )

        if due.amount <= ZERO:
            raise ValidationError(
                "Todos los vencimientos deben tener "
                "un importe positivo."
            )

        if due.amount_paid != ZERO:
            raise ValidationError(
                "No se pueden contabilizar facturas con importes "
                "ya cobrados en sus vencimientos."
            )

        calculated_total += due.amount

    calculated_total = _money(calculated_total)
    invoice_total = _money(invoice.total)

    if calculated_total != invoice_total:
        raise ValidationError(
            "Los vencimientos no suman exactamente el total "
            f"de la factura. Total factura: {invoice_total:.2f} €. "
            f"Total vencimientos: {calculated_total:.2f} €."
        )

    # La fecha de referencia será el vencimiento cronológicamente
    # más próximo, independientemente del número de plazo.
    first_due_date = min(
        due_dates,
        key=lambda due: due.due_date,
    ).due_date

    invoice.due_date = first_due_date

    if invoice.payment_term_id and not invoice.payment_term_name:
        invoice.payment_term_name = invoice.payment_term.name

    invoice.save(update_fields=[
        "due_date",
        "payment_term_name",
        "updated_at",
    ])

    return due_dates


# ============================================================
# CONTABILIZACIÓN DE FACTURAS DE VENTA
# ============================================================

@transaction.atomic
def post_sales_invoice(company, invoice):
    """
    Contabiliza una factura de venta emitida.

    Genera un asiento en el diario VEN:

      Debe:
        4300 Clientes, por el total de la factura.
        La línea queda asociada al cliente.

      Haber:
        700 Ventas, por cada base imponible agrupada por IVA.
        477 IVA repercutido, por cada cuota de IVA agrupada.

    También genera o valida los vencimientos de la factura.

    El asiento, los vencimientos y el cambio de estado
    se realizan en una única transacción.
    """

    if company is None or company.pk is None:
        raise ValidationError(
            "Debes indicar una empresa válida."
        )

    if not company.active:
        raise ValidationError(
            "La empresa está inactiva."
        )

    invoice_id = getattr(invoice, "pk", invoice)

    try:
        invoice = (
            SalesDocument.objects
            .select_for_update()
            .select_related(
                "company",
                "customer",
                "payment_term",
            )
            .get(
                pk=invoice_id,
                company=company,
            )
        )

    except (SalesDocument.DoesNotExist, TypeError, ValueError):
        raise ValidationError(
            "La factura no existe en la empresa indicada."
        )

    if invoice.document_type != "invoice":
        raise ValidationError(
            "Solo se pueden contabilizar facturas de venta."
        )

    if invoice.status != "issued":
        raise ValidationError(
            "La factura debe estar emitida y pendiente "
            "de contabilización."
        )

    if not invoice.customer_id:
        raise ValidationError(
            "La factura no tiene un cliente asociado."
        )

    if invoice.customer.company_id != company.pk:
        raise ValidationError(
            "El cliente de la factura pertenece a otra empresa."
        )

    existing_entry = JournalEntry.objects.filter(
        company=company,
        source_type="sales_invoice",
        source_id=invoice.pk,
    ).first()

    if existing_entry is not None:
        raise ValidationError(
            "Esta factura ya tiene un asiento contable asociado."
        )

    lines = list(
        invoice.lines.all().order_by("position", "id")
    )

    if not lines:
        raise ValidationError(
            "No se puede contabilizar una factura sin líneas."
        )

    journal = Journal.objects.filter(
        company=company,
        code=SALES_JOURNAL_CODE,
        active=True,
    ).first()

    if journal is None:
        raise ValidationError(
            "No existe un diario de ventas activo con código VEN."
        )

    customer_account = _get_account(
        company,
        CUSTOMER_ACCOUNT_CODE,
    )

    sales_account = _get_account(
        company,
        SALES_ACCOUNT_CODE,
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

    calculated_net = _money(
        sum(bases_by_vat.values(), ZERO)
    )

    calculated_tax = _money(
        sum(taxes_by_vat.values(), ZERO)
    )

    calculated_total = _money(
        calculated_net + calculated_tax
    )

    document_net = _money(invoice.net_total)
    document_tax = _money(invoice.tax_total)
    document_total = _money(invoice.total)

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

    # Preparar los vencimientos antes de contabilizar.
    # Si hay algún error, la transacción completa se revierte.
    _prepare_invoice_due_dates(invoice)

    # Línea de clientes: asociada al contacto de la factura.
    accounting_lines = [
        {
            "account": customer_account,
            "contact": invoice.customer,
            "description": (
                f"Cliente {invoice.contact_name} - "
                f"Factura {invoice.number}"
            )[:255],
            "debit": document_total,
            "credit": ZERO,
        }
    ]

    # Líneas de ventas agrupadas por tipo de IVA.
    for vat_rate in sorted(bases_by_vat):
        base = bases_by_vat[vat_rate]

        if base > ZERO:
            accounting_lines.append({
                "account": sales_account,
                "description": (
                    f"Ventas - IVA {vat_rate}% - "
                    f"Factura {invoice.number}"
                )[:255],
                "debit": ZERO,
                "credit": base,
            })

    # Líneas de IVA repercutido agrupadas por tipo.
    for vat_rate in sorted(taxes_by_vat):
        tax = taxes_by_vat[vat_rate]

        if tax > ZERO:
            accounting_lines.append({
                "account": vat_account,
                "description": (
                    f"IVA repercutido {vat_rate}% - "
                    f"Factura {invoice.number}"
                )[:255],
                "debit": ZERO,
                "credit": tax,
            })

    entry = create_journal_entry(
        company=company,
        journal=journal,
        entry_date=invoice.document_date,
        description=(
            f"Contabilización factura de venta {invoice.number}"
        ),
        external_reference=invoice.number,
        source_type="sales_invoice",
        source_id=invoice.pk,
        lines=accounting_lines,
    )

    entry = post_journal_entry(entry)

    invoice.status = "posted"

    invoice.save(update_fields=[
        "status",
        "updated_at",
    ])

    return entry
