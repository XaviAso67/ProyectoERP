
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from apps.accounts.models import Company
from apps.contacts.models import Contact
from apps.sales.models import SalesDueDate

from .models import (
    SalesPayment,
    SalesPaymentAllocation,
    SalesPaymentSequence,
)


CENT = Decimal("0.01")
ZERO = Decimal("0.00")


# ============================================================
# UTILIDADES
# ============================================================

def _money(value):
    """
    Convierte un importe a Decimal con dos decimales.

    Rechaza valores no numéricos, NaN e infinito.
    """
    try:
        result = Decimal(str(value))

        if not result.is_finite():
            raise ValidationError(
                "El importe debe ser un número finito."
            )

        return result.quantize(
            CENT,
            rounding=ROUND_HALF_UP,
        )

    except ValidationError:
        raise
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError(
            "El importe indicado no es válido."
        )


def _positive_money(value, field_name="importe"):
    amount = _money(value)

    if amount <= ZERO:
        raise ValidationError(
            f"El {field_name} debe ser mayor que cero."
        )

    return amount


def _get_company(company, lock=False):
    company_id = getattr(company, "pk", company)

    if not company_id:
        raise ValidationError(
            "Es necesario indicar una empresa."
        )

    queryset = Company.objects.all()

    if lock:
        queryset = queryset.select_for_update()

    try:
        return queryset.get(pk=company_id)
    except Company.DoesNotExist:
        raise ValidationError(
            "La empresa indicada no existe."
        )


def _get_payment(payment, lock=False):
    payment_id = getattr(payment, "pk", payment)

    if not payment_id:
        raise ValidationError(
            "Es necesario indicar un cobro."
        )

    queryset = SalesPayment.objects.all()

    if lock:
        queryset = queryset.select_for_update()

    try:
        return queryset.get(pk=payment_id)
    except SalesPayment.DoesNotExist:
        raise ValidationError(
            "El cobro indicado no existe."
        )


def _get_due_date(due_date, lock=False):
    due_date_id = getattr(due_date, "pk", due_date)

    if not due_date_id:
        raise ValidationError(
            "Es necesario indicar un vencimiento."
        )

    queryset = SalesDueDate.objects.select_related(
        "company",
        "invoice",
        "invoice__customer",
    )

    if lock:
        queryset = queryset.select_for_update()

    try:
        return queryset.get(pk=due_date_id)
    except SalesDueDate.DoesNotExist:
        raise ValidationError(
            "El vencimiento indicado no existe."
        )


def _get_allocation(allocation, lock=False):
    allocation_id = getattr(
        allocation,
        "pk",
        allocation,
    )

    if not allocation_id:
        raise ValidationError(
            "Es necesario indicar una asignación."
        )

    queryset = SalesPaymentAllocation.objects.all()

    if lock:
        queryset = queryset.select_for_update()

    try:
        return queryset.get(pk=allocation_id)
    except SalesPaymentAllocation.DoesNotExist:
        raise ValidationError(
            "La asignación indicada no existe."
        )


def _require_draft(payment):
    if payment.status != "draft":
        raise ValidationError(
            "Solo se pueden modificar cobros en estado borrador."
        )


def _get_locked_payment_and_allocation(allocation):
    """
    Bloquea primero el cobro y después la asignación.

    Este orden se utiliza también en las operaciones de alta
    y evita invertir el orden de adquisición de bloqueos.
    """
    allocation_id = getattr(
        allocation,
        "pk",
        allocation,
    )

    if not allocation_id:
        raise ValidationError(
            "Es necesario indicar una asignación."
        )

    try:
        payment_id = (
            SalesPaymentAllocation.objects
            .values_list("payment_id", flat=True)
            .get(pk=allocation_id)
        )
    except SalesPaymentAllocation.DoesNotExist:
        raise ValidationError(
            "La asignación indicada no existe."
        )

    payment = _get_payment(
        payment_id,
        lock=True,
    )

    allocation = _get_allocation(
        allocation_id,
        lock=True,
    )

    if allocation.payment_id != payment.pk:
        raise ValidationError(
            "La asignación ya no pertenece al cobro indicado."
        )

    return payment, allocation


# ============================================================
# NUMERACIÓN DE COBROS
# ============================================================

def _get_next_payment_number(company, payment_date):
    """
    Obtiene el siguiente número correlativo de cobro.

    La numeración es independiente por empresa y ejercicio.
    Ejemplo: COB-000001.
    """
    year = payment_date.year

    try:
        sequence = SalesPaymentSequence.objects.get(
            company=company,
            year=year,
        )
    except SalesPaymentSequence.DoesNotExist:
        try:
            with transaction.atomic():
                sequence = SalesPaymentSequence.objects.create(
                    company=company,
                    year=year,
                    prefix="COB",
                    next_number=1,
                    padding=6,
                    active=True,
                )
        except IntegrityError:
            sequence = SalesPaymentSequence.objects.get(
                company=company,
                year=year,
            )

    sequence = SalesPaymentSequence.objects.select_for_update().get(
        pk=sequence.pk,
    )

    if not sequence.active:
        raise ValidationError(
            f"La secuencia de cobros del ejercicio {year} "
            "está desactivada."
        )

    number = (
        f"{sequence.prefix}-"
        f"{sequence.next_number:0{sequence.padding}d}"
    )

    sequence.next_number += 1
    sequence.save(
        update_fields=[
            "next_number",
            "updated_at",
        ],
    )

    return number


# ============================================================
# CREACIÓN DE COBROS
# ============================================================

@transaction.atomic
def create_sales_payment(
    company,
    customer,
    payment_date=None,
    amount=None,
    payment_method="transfer",
    bank_account=None,
    cash_register=None,
    reference="",
    notes="",
    created_by=None,
):
    """
    Crea un cobro de cliente en estado borrador.

    No genera asiento contable.
    """
    company = _get_company(company)

    customer_id = getattr(
        customer,
        "pk",
        customer,
    )

    if not customer_id:
        raise ValidationError(
            "Es necesario seleccionar un cliente."
        )

    try:
        customer = Contact.objects.get(
            pk=customer_id,
            company=company,
        )
    except Contact.DoesNotExist:
        raise ValidationError(
            "El cliente no existe o no pertenece a la empresa activa."
        )

    if payment_date is None:
        payment_date = timezone.localdate()

    amount = _positive_money(
        amount,
        "importe del cobro",
    )

    number = _get_next_payment_number(
        company,
        payment_date,
    )

    payment = SalesPayment(
        company=company,
        customer=customer,
        number=number,
        payment_date=payment_date,
        amount=amount,
        payment_method=payment_method,
        bank_account=bank_account,
        cash_register=cash_register,
        reference=(reference or "").strip(),
        notes=(notes or "").strip(),
        status="draft",
        created_by=created_by,
    )

    payment.save()

    return payment


# ============================================================
# CONSULTA DE IMPORTES DISPONIBLES
# ============================================================

def get_due_date_available_amount(
    due_date,
    exclude_payment=None,
):
    """
    Calcula cuánto importe puede asignarse todavía a un vencimiento.

    Tiene en cuenta:
    - Importe original del vencimiento.
    - Importes ya cobrados y contabilizados.
    - Asignaciones reservadas en otros cobros en borrador.

    Las asignaciones contabilizadas ya están reflejadas en
    SalesDueDate.amount_paid y no se descuentan dos veces.
    """
    due_date = _get_due_date(due_date)

    reserved = SalesPaymentAllocation.objects.filter(
        due_date=due_date,
        payment__status="draft",
    )

    if exclude_payment is not None:
        exclude_id = getattr(
            exclude_payment,
            "pk",
            exclude_payment,
        )

        reserved = reserved.exclude(
            payment_id=exclude_id,
        )

    reserved_total = reserved.aggregate(
        total=Sum("amount"),
    )["total"] or ZERO

    available = (
        due_date.amount
        - due_date.amount_paid
        - reserved_total
    )

    return max(
        _money(available),
        ZERO,
    )


def get_payment_unallocated_amount(payment):
    """
    Importe del cobro que todavía no está asignado a vencimientos.

    Los cobros cancelados no pueden generar anticipos disponibles.
    """
    payment = _get_payment(payment)

    if payment.status == "cancelled":
        return ZERO

    allocated = payment.allocations.aggregate(
        total=Sum("amount"),
    )["total"] or ZERO

    return max(
        _money(payment.amount - allocated),
        ZERO,
    )


# ============================================================
# VALIDACIÓN DE ASIGNACIONES
# ============================================================

def _validate_payment_due_date(payment, due_date):
    if payment.company_id != due_date.company_id:
        raise ValidationError(
            "El cobro y el vencimiento pertenecen a empresas distintas."
        )

    if payment.customer_id != due_date.invoice.customer_id:
        raise ValidationError(
            "El vencimiento pertenece a otro cliente."
        )

    if due_date.invoice.document_type != "invoice":
        raise ValidationError(
            "Solo se pueden cobrar vencimientos de facturas."
        )

    if due_date.invoice.status != "posted":
        raise ValidationError(
            "Solo se pueden asignar cobros a facturas contabilizadas."
        )


def _validate_due_date_capacity(
    due_date,
    amount,
    exclude_payment=None,
):
    available = get_due_date_available_amount(
        due_date,
        exclude_payment=exclude_payment,
    )

    if amount > available:
        raise ValidationError(
            "El importe supera el saldo disponible del vencimiento. "
            f"Disponible: {available:.2f}."
        )


def _validate_payment_capacity(
    payment,
    amount,
    exclude_allocation=None,
):
    allocations = payment.allocations.all()

    if exclude_allocation is not None:
        allocations = allocations.exclude(
            pk=exclude_allocation.pk,
        )

    allocated = allocations.aggregate(
        total=Sum("amount"),
    )["total"] or ZERO

    available = _money(
        payment.amount - allocated,
    )

    if amount > available:
        raise ValidationError(
            "El importe supera el saldo disponible del cobro. "
            f"Disponible: {available:.2f}."
        )


# ============================================================
# ASIGNACIÓN DE COBROS A VENCIMIENTOS
# ============================================================

@transaction.atomic
def add_payment_allocation(
    payment,
    due_date,
    amount,
):
    """
    Añade una asignación de un cobro en borrador a un vencimiento.

    Un cobro puede asignarse a varios vencimientos.
    Un vencimiento puede recibir varios cobros.
    """
    payment = _get_payment(
        payment,
        lock=True,
    )

    _require_draft(payment)

    due_date = _get_due_date(
        due_date,
        lock=True,
    )

    amount = _positive_money(
        amount,
        "importe de la asignación",
    )

    _validate_payment_due_date(
        payment,
        due_date,
    )

    if SalesPaymentAllocation.objects.filter(
        payment=payment,
        due_date=due_date,
    ).exists():
        raise ValidationError(
            "Este cobro ya tiene una asignación para ese vencimiento. "
            "Modifica la asignación existente."
        )

    _validate_due_date_capacity(
        due_date,
        amount,
        exclude_payment=payment,
    )

    _validate_payment_capacity(
        payment,
        amount,
    )

    allocation = SalesPaymentAllocation(
        payment=payment,
        due_date=due_date,
        amount=amount,
    )

    allocation.save()

    return allocation


@transaction.atomic
def update_payment_allocation(
    allocation,
    amount,
):
    """
    Modifica una asignación de un cobro en borrador.
    """
    payment, allocation = _get_locked_payment_and_allocation(
        allocation,
    )

    _require_draft(payment)

    amount = _positive_money(
        amount,
        "importe de la asignación",
    )

    due_date = _get_due_date(
        allocation.due_date_id,
        lock=True,
    )

    _validate_payment_due_date(
        payment,
        due_date,
    )

    _validate_due_date_capacity(
        due_date,
        amount,
        exclude_payment=payment,
    )

    _validate_payment_capacity(
        payment,
        amount,
        exclude_allocation=allocation,
    )

    allocation.amount = amount
    allocation.save()

    return allocation


@transaction.atomic
def remove_payment_allocation(allocation):
    """
    Elimina una asignación únicamente si el cobro está en borrador.
    """
    payment, allocation = _get_locked_payment_and_allocation(
        allocation,
    )

    _require_draft(payment)

    allocation.delete()


# ============================================================
# CONSULTAS DE COBROS
# ============================================================

def get_payment_allocations(payment):
    """
    Devuelve las asignaciones de un cobro con sus vencimientos y facturas.
    """
    payment = _get_payment(payment)

    return (
        payment.allocations
        .select_related(
            "due_date",
            "due_date__invoice",
            "due_date__invoice__customer",
        )
        .order_by(
            "due_date__due_date",
            "id",
        )
    )


def get_customer_unpaid_due_dates(company, customer):
    """
    Devuelve vencimientos con saldo disponible para un cliente.

    Solo incluye vencimientos de facturas contabilizadas.
    """
    company_id = getattr(
        company,
        "pk",
        company,
    )

    customer_id = getattr(
        customer,
        "pk",
        customer,
    )

    due_dates = (
        SalesDueDate.objects
        .filter(
            company_id=company_id,
            invoice__customer_id=customer_id,
            invoice__document_type="invoice",
            invoice__status="posted",
        )
        .select_related(
            "invoice",
            "invoice__customer",
        )
        .order_by(
            "due_date",
            "id",
        )
    )

    result = []

    for due_date in due_dates:
        available = get_due_date_available_amount(
            due_date,
        )

        if available > ZERO:
            result.append({
                "due_date": due_date,
                "available_amount": available,
            })

    return result


# ============================================================
# CONTABILIZACIÓN DE COBROS
# ============================================================

@transaction.atomic
def post_sales_payment(payment, posted_by=None):
    """
    Contabiliza un cobro de cliente.

    - Importe asignado a facturas: cuenta 4300.
    - Importe no asignado: cuenta 438.
    - Entrada de dinero: cuenta bancaria 572 o caja 570.

    Actualiza los vencimientos y las asignaciones dentro
    de la misma transacción.

    Las asignaciones iniciales quedan cubiertas por el asiento
    original del cobro. No se guarda ese asiento en
    allocation.application_entry, que queda reservado para
    las aplicaciones posteriores de anticipos.
    """
    from apps.accounting.models import Account
    from apps.accounting.services import (
        create_journal_entry,
        post_journal_entry,
    )

    payment = _get_payment(
        payment,
        lock=True,
    )

    if payment.status != "draft":
        raise ValidationError(
            "Solo se pueden contabilizar cobros en borrador."
        )

    if payment.journal_entry_id:
        raise ValidationError(
            "Este cobro ya tiene un asiento contable asociado."
        )

    payment.amount = _positive_money(
        payment.amount,
        "importe del cobro",
    )

    # --------------------------------------------------------
    # Comprobar banco o caja
    # --------------------------------------------------------

    if payment.bank_account_id:
        bank_account = payment.bank_account

        if (
            bank_account.company_id != payment.company_id
            or not bank_account.active
        ):
            raise ValidationError(
                "La cuenta bancaria no es válida para la empresa."
            )

        treasury_account = bank_account.accounting_account
        journal = bank_account.journal

    elif payment.cash_register_id:
        cash_register = payment.cash_register

        if (
            cash_register.company_id != payment.company_id
            or not cash_register.active
        ):
            raise ValidationError(
                "La caja no es válida para la empresa."
            )

        treasury_account = cash_register.accounting_account
        journal = cash_register.journal

    else:
        raise ValidationError(
            "El cobro debe tener una cuenta bancaria o caja."
        )

    if (
        not treasury_account
        or not treasury_account.active
        or treasury_account.is_group
        or treasury_account.company_id != payment.company_id
    ):
        raise ValidationError(
            "La cuenta contable de banco o caja no es válida."
        )

    if (
        not journal
        or not journal.active
        or journal.company_id != payment.company_id
    ):
        raise ValidationError(
            "El diario contable no es válido para la empresa."
        )

    # --------------------------------------------------------
    # Bloquear y comprobar asignaciones
    # --------------------------------------------------------

    allocations = list(
        SalesPaymentAllocation.objects
        .select_for_update()
        .filter(payment=payment)
        .order_by("id")
    )

    assigned_total = ZERO
    due_dates = {}

    for allocation in allocations:
        amount = _positive_money(
            allocation.amount,
            "importe de la asignación",
        )

        due_date = _get_due_date(
            allocation.due_date_id,
            lock=True,
        )

        _validate_payment_due_date(
            payment,
            due_date,
        )

        available = get_due_date_available_amount(
            due_date,
            exclude_payment=payment,
        )

        if amount > available:
            raise ValidationError(
                "El vencimiento de "
                f"{due_date.invoice.number} ya no dispone de saldo "
                f"suficiente. Disponible: {available:.2f}."
            )

        due_dates[due_date.pk] = due_date
        assigned_total += amount

    assigned_total = _money(assigned_total)

    if assigned_total > payment.amount:
        raise ValidationError(
            "Las asignaciones superan el importe total del cobro."
        )

    advance_amount = _money(
        payment.amount - assigned_total
    )

    # --------------------------------------------------------
    # Obtener cuentas contables 4300 y 438
    # --------------------------------------------------------

    customer_account = None
    advance_account = None

    if assigned_total > ZERO:
        customer_account = Account.objects.filter(
            company=payment.company,
            code="4300",
            active=True,
            is_group=False,
        ).first()

        if not customer_account:
            raise ValidationError(
                "No existe una cuenta 4300 activa para clientes."
            )

    if advance_amount > ZERO:
        advance_account = Account.objects.filter(
            company=payment.company,
            code="438",
            active=True,
            is_group=False,
        ).first()

        if not advance_account:
            raise ValidationError(
                "No existe una cuenta 438 activa para anticipos."
            )

    # --------------------------------------------------------
    # Preparar líneas del asiento
    # --------------------------------------------------------

    lines = [
        {
            "account": treasury_account,
            "debit": payment.amount,
            "credit": ZERO,
            "contact": None,
        },
    ]

    if assigned_total > ZERO:
        lines.append({
            "account": customer_account,
            "debit": ZERO,
            "credit": assigned_total,
            "contact": payment.customer,
        })

    if advance_amount > ZERO:
        lines.append({
            "account": advance_account,
            "debit": ZERO,
            "credit": advance_amount,
            "contact": payment.customer,
        })

    # --------------------------------------------------------
    # Crear y contabilizar asiento
    # --------------------------------------------------------

    entry = create_journal_entry(
        company=payment.company,
        journal=journal,
        entry_date=payment.payment_date,
        description=f"Cobro {payment.number}",
        source_type="sales_payment",
        source_id=payment.pk,
        lines=lines,
    )

    entry = post_journal_entry(entry)

    # --------------------------------------------------------
    # Marcar cobro contabilizado
    # --------------------------------------------------------

    payment.journal_entry = entry
    payment.status = "posted"

    payment.save(
        update_fields=[
            "journal_entry",
            "status",
        ],
    )

    # --------------------------------------------------------
    # Actualizar vencimientos y asignaciones
    # --------------------------------------------------------

    for allocation in allocations:
        due_date = due_dates[allocation.due_date_id]

        due_date.amount_paid = _money(
            due_date.amount_paid + allocation.amount
        )

        due_date.save(
            update_fields=[
                "amount_paid",
            ],
        )

        # La asignación inicial queda cubierta por payment.journal_entry.
        # application_entry se reserva para aplicaciones posteriores
        # de anticipos, que generan un asiento independiente.

    return payment


# ============================================================
# APLICACIÓN POSTERIOR DE ANTICIPOS A FACTURAS
# ============================================================

@transaction.atomic
def apply_sales_payment_advance(
    payment,
    due_date,
    amount,
):
    """
    Aplica una parte del anticipo de un cobro ya contabilizado
    al vencimiento de una factura pendiente.

    No genera ningún movimiento bancario ni de caja.

    Asiento contable:
        Debe: 438 - Anticipos de clientes.
        Haber: 4300 - Clientes.

    El asiento se registra en el diario general GEN.
    """

    from apps.accounting.models import Account, Journal
    from apps.accounting.services import (
        create_journal_entry,
        post_journal_entry,
    )

    # --------------------------------------------------------
    # 1. Bloquear y comprobar el cobro
    # --------------------------------------------------------

    payment = _get_payment(
        payment,
        lock=True,
    )

    if payment.status != "posted":
        raise ValidationError(
            "Solo se pueden aplicar anticipos de cobros contabilizados."
        )

    if not payment.journal_entry_id:
        raise ValidationError(
            "El cobro no tiene un asiento contable asociado."
        )

    if not payment.journal_entry.posted:
        raise ValidationError(
            "El asiento original del cobro no está contabilizado."
        )

    # --------------------------------------------------------
    # 2. Bloquear y comprobar el vencimiento
    # --------------------------------------------------------

    due_date = _get_due_date(
        due_date,
        lock=True,
    )

    _validate_payment_due_date(
        payment,
        due_date,
    )

    amount = _positive_money(
        amount,
        "importe de la aplicación del anticipo",
    )

    # --------------------------------------------------------
    # 3. Comprobar saldo del anticipo
    # --------------------------------------------------------

    available_advance = get_payment_unallocated_amount(
        payment,
    )

    if amount > available_advance:
        raise ValidationError(
            "El importe supera el anticipo disponible. "
            f"Disponible: {available_advance:.2f}."
        )

    # --------------------------------------------------------
    # 4. Comprobar saldo del vencimiento
    # --------------------------------------------------------

    available_due = get_due_date_available_amount(
        due_date,
    )

    if amount > available_due:
        raise ValidationError(
            "El importe supera el saldo pendiente del vencimiento. "
            f"Disponible: {available_due:.2f}."
        )

    # Una asignación por cobro y vencimiento.
    if SalesPaymentAllocation.objects.filter(
        payment=payment,
        due_date=due_date,
    ).exists():
        raise ValidationError(
            "Este cobro ya tiene una asignación para ese vencimiento. "
            "No se puede crear otra aplicación independiente."
        )

    # --------------------------------------------------------
    # 5. Obtener diario general GEN
    # --------------------------------------------------------

    journal = Journal.objects.filter(
        company=payment.company,
        code="GEN",
        journal_type="general",
        active=True,
    ).first()

    if not journal:
        raise ValidationError(
            "No existe un diario general GEN activo "
            "para esta empresa."
        )

    # --------------------------------------------------------
    # 6. Obtener cuentas contables 438 y 4300
    # --------------------------------------------------------

    advance_account = Account.objects.filter(
        company=payment.company,
        code="438",
        active=True,
        is_group=False,
    ).first()

    if not advance_account:
        raise ValidationError(
            "No existe una cuenta 438 activa para anticipos."
        )

    customer_account = Account.objects.filter(
        company=payment.company,
        code="4300",
        active=True,
        is_group=False,
    ).first()

    if not customer_account:
        raise ValidationError(
            "No existe una cuenta 4300 activa para clientes."
        )

    # --------------------------------------------------------
    # 7. Crear y contabilizar asiento de aplicación
    # --------------------------------------------------------

    entry = create_journal_entry(
        company=payment.company,
        journal=journal,
        entry_date=timezone.localdate(),
        description=(
            f"Aplicación anticipo {payment.number} "
            f"a factura {due_date.invoice.number}"
        ),
        source_type="sales_payment_advance",
        source_id=None,
        external_reference=(
            f"Cobro {payment.number} | "
            f"Vencimiento {due_date.pk}"
        ),
        lines=[
            {
                "account": advance_account,
                "debit": amount,
                "credit": ZERO,
                "contact": payment.customer,
            },
            {
                "account": customer_account,
                "debit": ZERO,
                "credit": amount,
                "contact": payment.customer,
            },
        ],
    )

    entry = post_journal_entry(entry)

    # --------------------------------------------------------
    # 8. Crear asignación del anticipo
    # --------------------------------------------------------

    allocation = SalesPaymentAllocation(
        payment=payment,
        due_date=due_date,
        amount=amount,
        application_entry=entry,
    )

    allocation.save()

    # --------------------------------------------------------
    # 9. Actualizar importe cobrado del vencimiento
    # --------------------------------------------------------

    due_date.amount_paid = _money(
        due_date.amount_paid + amount
    )

    due_date.save(
        update_fields=[
            "amount_paid",
        ],
    )

    return allocation


# ============================================================
# UTILIDADES DE PAGOS A PROVEEDORES
# ============================================================

def _get_purchase_payment(payment, lock=False):
    from .models import PurchasePayment

    payment_id = getattr(payment, "pk", payment)

    if not payment_id:
        raise ValidationError("Es necesario indicar un pago.")

    queryset = PurchasePayment.objects.all()

    if lock:
        queryset = queryset.select_for_update()

    try:
        return queryset.get(pk=payment_id)
    except PurchasePayment.DoesNotExist:
        raise ValidationError("El pago indicado no existe.")


def _get_purchase_due_date(due_date, lock=False):
    from apps.purchases.models import PurchaseDueDate

    due_date_id = getattr(due_date, "pk", due_date)

    if not due_date_id:
        raise ValidationError("Es necesario indicar un vencimiento.")

    queryset = PurchaseDueDate.objects.select_related(
        "company",
        "invoice",
        "invoice__supplier",
    )

    if lock:
        queryset = queryset.select_for_update()

    try:
        return queryset.get(pk=due_date_id)
    except PurchaseDueDate.DoesNotExist:
        raise ValidationError("El vencimiento indicado no existe.")


def _get_purchase_allocation(allocation, lock=False):
    from .models import PurchasePaymentAllocation

    allocation_id = getattr(allocation, "pk", allocation)

    if not allocation_id:
        raise ValidationError("Es necesario indicar una asignación.")

    queryset = PurchasePaymentAllocation.objects.all()

    if lock:
        queryset = queryset.select_for_update()

    try:
        return queryset.get(pk=allocation_id)
    except PurchasePaymentAllocation.DoesNotExist:
        raise ValidationError("La asignación indicada no existe.")


def _require_purchase_draft(payment):
    if payment.status != "draft":
        raise ValidationError(
            "Solo se pueden modificar pagos en estado borrador."
        )


def _get_locked_purchase_payment_and_allocation(allocation):
    from .models import PurchasePaymentAllocation

    allocation_id = getattr(allocation, "pk", allocation)

    if not allocation_id:
        raise ValidationError("Es necesario indicar una asignación.")

    try:
        payment_id = (
            PurchasePaymentAllocation.objects
            .values_list("payment_id", flat=True)
            .get(pk=allocation_id)
        )
    except PurchasePaymentAllocation.DoesNotExist:
        raise ValidationError("La asignación indicada no existe.")

    payment = _get_purchase_payment(payment_id, lock=True)
    allocation = _get_purchase_allocation(allocation_id, lock=True)

    if allocation.payment_id != payment.pk:
        raise ValidationError(
            "La asignación ya no pertenece al pago indicado."
        )

    return payment, allocation


# ============================================================
# NUMERACIÓN DE PAGOS A PROVEEDORES
# ============================================================

def _get_next_purchase_payment_number(company, payment_date):
    from .models import PurchasePaymentSequence

    year = payment_date.year

    try:
        sequence = PurchasePaymentSequence.objects.get(
            company=company,
            year=year,
        )
    except PurchasePaymentSequence.DoesNotExist:
        try:
            with transaction.atomic():
                sequence = PurchasePaymentSequence.objects.create(
                    company=company,
                    year=year,
                    prefix="PAG",
                    next_number=1,
                    padding=6,
                    active=True,
                )
        except IntegrityError:
            sequence = PurchasePaymentSequence.objects.get(
                company=company,
                year=year,
            )

    sequence = (
        PurchasePaymentSequence.objects
        .select_for_update()
        .get(pk=sequence.pk)
    )

    if not sequence.active:
        raise ValidationError(
            f"La secuencia de pagos del ejercicio {year} está desactivada."
        )

    number = (
        f"{sequence.prefix}-"
        f"{sequence.next_number:0{sequence.padding}d}"
    )

    sequence.next_number += 1
    sequence.save(update_fields=["next_number", "updated_at"])

    return number


# ============================================================
# CREACIÓN DE PAGOS A PROVEEDORES
# ============================================================

@transaction.atomic
def create_purchase_payment(
    company,
    supplier,
    payment_date=None,
    amount=None,
    payment_method="transfer",
    bank_account=None,
    cash_register=None,
    reference="",
    notes="",
    created_by=None,
):
    """
    Crea un pago a proveedor en borrador. No genera asiento contable.
    """
    from .models import PurchasePayment

    company = _get_company(company)
    supplier_id = getattr(supplier, "pk", supplier)

    if not supplier_id:
        raise ValidationError("Es necesario seleccionar un proveedor.")

    try:
        supplier = Contact.objects.get(
            pk=supplier_id,
            company=company,
        )
    except Contact.DoesNotExist:
        raise ValidationError(
            "El proveedor no existe o no pertenece a la empresa activa."
        )

    if supplier.contact_type not in (Contact.SUPPLIER, Contact.BOTH):
        raise ValidationError(
            "El contacto seleccionado no está configurado como proveedor."
        )

    if payment_date is None:
        payment_date = timezone.localdate()

    amount = _positive_money(
        amount,
        "importe del pago",
    )

    number = _get_next_purchase_payment_number(
        company,
        payment_date,
    )

    payment = PurchasePayment(
        company=company,
        supplier=supplier,
        number=number,
        payment_date=payment_date,
        amount=amount,
        payment_method=payment_method,
        bank_account=bank_account,
        cash_register=cash_register,
        reference=(reference or "").strip(),
        notes=(notes or "").strip(),
        status="draft",
        created_by=created_by,
    )

    payment.save()

    return payment


# ============================================================
# CONSULTA DE IMPORTES DISPONIBLES DE COMPRAS
# ============================================================

def get_purchase_due_date_available_amount(
    due_date,
    exclude_payment=None,
):
    """
    Saldo disponible del vencimiento, descontando:
    - importes ya pagados;
    - asignaciones reservadas en otros pagos en borrador.
    """
    from .models import PurchasePaymentAllocation

    due_date = _get_purchase_due_date(due_date)

    reserved = PurchasePaymentAllocation.objects.filter(
        due_date=due_date,
        payment__status="draft",
    )

    if exclude_payment is not None:
        exclude_id = getattr(
            exclude_payment,
            "pk",
            exclude_payment,
        )

        reserved = reserved.exclude(
            payment_id=exclude_id,
        )

    reserved_total = reserved.aggregate(
        total=Sum("amount"),
    )["total"] or ZERO

    available = (
        due_date.amount
        - due_date.amount_paid
        - reserved_total
    )

    return max(
        _money(available),
        ZERO,
    )


def get_purchase_payment_unallocated_amount(payment):
    payment = _get_purchase_payment(payment)

    if payment.status == "cancelled":
        return ZERO

    allocated = payment.allocations.aggregate(
        total=Sum("amount"),
    )["total"] or ZERO

    return max(
        _money(payment.amount - allocated),
        ZERO,
    )


# ============================================================
# VALIDACIÓN Y CAPACIDAD DE ASIGNACIONES DE COMPRAS
# ============================================================

def _validate_purchase_payment_due_date(payment, due_date):
    if payment.company_id != due_date.company_id:
        raise ValidationError(
            "El pago y el vencimiento pertenecen a empresas distintas."
        )

    if payment.supplier_id != due_date.invoice.supplier_id:
        raise ValidationError(
            "El vencimiento pertenece a otro proveedor."
        )

    if due_date.invoice.document_type != "bill":
        raise ValidationError(
            "Solo se pueden pagar vencimientos de facturas de compra."
        )

    if due_date.invoice.status != "posted":
        raise ValidationError(
            "Solo se pueden asignar pagos a facturas contabilizadas."
        )


def _validate_purchase_due_date_capacity(
    due_date,
    amount,
    exclude_payment=None,
):
    available = get_purchase_due_date_available_amount(
        due_date,
        exclude_payment=exclude_payment,
    )

    if amount > available:
        raise ValidationError(
            "El importe supera el saldo disponible del vencimiento. "
            f"Disponible: {available:.2f}."
        )


def _validate_purchase_payment_capacity(
    payment,
    amount,
    exclude_allocation=None,
):
    allocations = payment.allocations.all()

    if exclude_allocation is not None:
        allocations = allocations.exclude(
            pk=exclude_allocation.pk,
        )

    allocated = allocations.aggregate(
        total=Sum("amount"),
    )["total"] or ZERO

    available = _money(
        payment.amount - allocated,
    )

    if amount > available:
        raise ValidationError(
            "El importe supera el saldo disponible del pago. "
            f"Disponible: {available:.2f}."
        )


# ============================================================
# ASIGNACIÓN DE PAGOS A VENCIMIENTOS DE PROVEEDORES
# ============================================================

@transaction.atomic
def add_purchase_payment_allocation(
    payment,
    due_date,
    amount,
):
    from .models import PurchasePaymentAllocation

    payment = _get_purchase_payment(
        payment,
        lock=True,
    )

    _require_purchase_draft(payment)

    due_date = _get_purchase_due_date(
        due_date,
        lock=True,
    )

    amount = _positive_money(
        amount,
        "importe de la asignación",
    )

    _validate_purchase_payment_due_date(
        payment,
        due_date,
    )

    if PurchasePaymentAllocation.objects.filter(
        payment=payment,
        due_date=due_date,
    ).exists():
        raise ValidationError(
            "Este pago ya tiene una asignación para ese vencimiento. "
            "Modifica la asignación existente."
        )

    _validate_purchase_due_date_capacity(
        due_date,
        amount,
        exclude_payment=payment,
    )

    _validate_purchase_payment_capacity(
        payment,
        amount,
    )

    allocation = PurchasePaymentAllocation(
        payment=payment,
        due_date=due_date,
        amount=amount,
    )

    allocation.save()

    return allocation


@transaction.atomic
def update_purchase_payment_allocation(
    allocation,
    amount,
):
    payment, allocation = _get_locked_purchase_payment_and_allocation(
        allocation,
    )

    _require_purchase_draft(payment)

    amount = _positive_money(
        amount,
        "importe de la asignación",
    )

    due_date = _get_purchase_due_date(
        allocation.due_date_id,
        lock=True,
    )

    _validate_purchase_payment_due_date(
        payment,
        due_date,
    )

    _validate_purchase_due_date_capacity(
        due_date,
        amount,
        exclude_payment=payment,
    )

    _validate_purchase_payment_capacity(
        payment,
        amount,
        exclude_allocation=allocation,
    )

    allocation.amount = amount
    allocation.save()

    return allocation


@transaction.atomic
def remove_purchase_payment_allocation(allocation):
    payment, allocation = _get_locked_purchase_payment_and_allocation(
        allocation
    )

    _require_purchase_draft(payment)

    allocation.delete()


# ============================================================
# CONSULTAS DE PAGOS A PROVEEDORES
# ============================================================

def get_purchase_payment_allocations(payment):
    payment = _get_purchase_payment(payment)

    return (
        payment.allocations
        .select_related(
            "due_date",
            "due_date__invoice",
            "due_date__invoice__supplier",
        )
        .order_by(
            "due_date__due_date",
            "id",
        )
    )


def get_supplier_unpaid_due_dates(company, supplier):
    """
    Devuelve vencimientos de facturas de compra contabilizadas
    que todavía tienen saldo disponible.
    """
    from apps.purchases.models import PurchaseDueDate

    company_id = getattr(
        company,
        "pk",
        company,
    )

    supplier_id = getattr(
        supplier,
        "pk",
        supplier,
    )

    due_dates = (
        PurchaseDueDate.objects
        .filter(
            company_id=company_id,
            invoice__supplier_id=supplier_id,
            invoice__document_type="bill",
            invoice__status="posted",
        )
        .select_related(
            "invoice",
            "invoice__supplier",
        )
        .order_by(
            "due_date",
            "id",
        )
    )

    result = []

    for due_date in due_dates:
        available = get_purchase_due_date_available_amount(
            due_date,
        )

        if available > ZERO:
            result.append({
                "due_date": due_date,
                "available_amount": available,
            })

    return result


# ============================================================
# CONTABILIZACIÓN DE PAGOS A PROVEEDORES
# ============================================================

@transaction.atomic
def post_purchase_payment(payment, posted_by=None):
    """
    Contabiliza un pago a proveedor.

    - Importe asignado a facturas: Debe 4000.
    - Importe no asignado (anticipo): Debe 407.
    - Salida de dinero: Haber 572 bancos o 570 caja.

    Actualiza vencimientos y asignaciones en la misma transacción.

    Las asignaciones iniciales quedan cubiertas por el asiento
    original del pago. No se guarda ese asiento en
    allocation.application_entry, reservado para aplicaciones
    posteriores de anticipos.
    """
    from apps.accounting.models import Account
    from apps.accounting.services import (
        create_journal_entry,
        post_journal_entry,
    )

    from .models import PurchasePaymentAllocation

    payment = _get_purchase_payment(
        payment,
        lock=True,
    )

    if payment.status != "draft":
        raise ValidationError(
            "Solo se pueden contabilizar pagos en borrador."
        )

    if payment.journal_entry_id:
        raise ValidationError(
            "Este pago ya tiene un asiento contable asociado."
        )

    payment.amount = _positive_money(
        payment.amount,
        "importe del pago",
    )

    # --------------------------------------------------------
    # Banco o caja
    # --------------------------------------------------------

    if payment.bank_account_id:
        treasury_source = payment.bank_account

        if (
            treasury_source.company_id != payment.company_id
            or not treasury_source.active
        ):
            raise ValidationError(
                "La cuenta bancaria no es válida para la empresa."
            )

        treasury_account = treasury_source.accounting_account
        journal = treasury_source.journal

    elif payment.cash_register_id:
        treasury_source = payment.cash_register

        if (
            treasury_source.company_id != payment.company_id
            or not treasury_source.active
        ):
            raise ValidationError(
                "La caja no es válida para la empresa."
            )

        treasury_account = treasury_source.accounting_account
        journal = treasury_source.journal

    else:
        raise ValidationError(
            "El pago debe tener una cuenta bancaria o caja."
        )

    if (
        not treasury_account
        or not treasury_account.active
        or treasury_account.is_group
        or treasury_account.company_id != payment.company_id
    ):
        raise ValidationError(
            "La cuenta contable de banco o caja no es válida."
        )

    if (
        not journal
        or not journal.active
        or journal.company_id != payment.company_id
    ):
        raise ValidationError(
            "El diario contable no es válido para la empresa."
        )

    # --------------------------------------------------------
    # Bloquear asignaciones y vencimientos
    # --------------------------------------------------------

    allocations = list(
        PurchasePaymentAllocation.objects
        .select_for_update()
        .filter(payment=payment)
        .order_by("id")
    )

    assigned_total = ZERO
    due_dates = {}

    for allocation in allocations:
        amount = _positive_money(
            allocation.amount,
            "importe de la asignación",
        )

        due_date = _get_purchase_due_date(
            allocation.due_date_id,
            lock=True,
        )

        _validate_purchase_payment_due_date(
            payment,
            due_date,
        )

        available = get_purchase_due_date_available_amount(
            due_date,
            exclude_payment=payment,
        )

        if amount > available:
            raise ValidationError(
                f"El vencimiento de {due_date.invoice.number} ya no "
                f"dispone de saldo suficiente. Disponible: {available:.2f}."
            )

        due_dates[due_date.pk] = due_date
        assigned_total += amount

    assigned_total = _money(assigned_total)

    if assigned_total > payment.amount:
        raise ValidationError(
            "Las asignaciones superan el importe total del pago."
        )

    advance_amount = _money(
        payment.amount - assigned_total,
    )

    # --------------------------------------------------------
    # Obtener cuentas contables 4000 y 407
    # --------------------------------------------------------

    supplier_account = None
    advance_account = None

    if assigned_total > ZERO:
        supplier_account = Account.objects.filter(
            company=payment.company,
            code="4000",
            active=True,
            is_group=False,
        ).first()

        if not supplier_account:
            raise ValidationError(
                "No existe una cuenta 4000 activa para proveedores."
            )

    if advance_amount > ZERO:
        advance_account = Account.objects.filter(
            company=payment.company,
            code="407",
            active=True,
            is_group=False,
        ).first()

        if not advance_account:
            raise ValidationError(
                "No existe una cuenta 407 activa para anticipos a proveedores."
            )

    # --------------------------------------------------------
    # Preparar líneas del asiento
    # --------------------------------------------------------

    lines = [{
        "account": treasury_account,
        "debit": ZERO,
        "credit": payment.amount,
        "contact": None,
    }]

    if assigned_total > ZERO:
        lines.append({
            "account": supplier_account,
            "debit": assigned_total,
            "credit": ZERO,
            "contact": payment.supplier,
        })

    if advance_amount > ZERO:
        lines.append({
            "account": advance_account,
            "debit": advance_amount,
            "credit": ZERO,
            "contact": payment.supplier,
        })

    # --------------------------------------------------------
    # Crear y contabilizar asiento
    # --------------------------------------------------------

    entry = create_journal_entry(
        company=payment.company,
        journal=journal,
        entry_date=payment.payment_date,
        description=f"Pago {payment.number}",
        source_type="purchase_payment",
        source_id=payment.pk,
        lines=lines,
    )

    entry = post_journal_entry(entry)

    # --------------------------------------------------------
    # Marcar pago contabilizado
    # --------------------------------------------------------

    payment.journal_entry = entry
    payment.status = "posted"

    payment.save(
        update_fields=[
            "journal_entry",
            "status",
        ],
    )

    # --------------------------------------------------------
    # Actualizar vencimientos
    # --------------------------------------------------------

    for allocation in allocations:
        due_date = due_dates[allocation.due_date_id]

        due_date.amount_paid = _money(
            due_date.amount_paid + allocation.amount
        )

        due_date.save(
            update_fields=[
                "amount_paid",
            ],
        )

        # La asignación inicial queda cubierta por payment.journal_entry.
        # application_entry se reserva para aplicaciones posteriores
        # de anticipos, que generan un asiento independiente.

    return payment


# ============================================================
# APLICACIÓN POSTERIOR DE ANTICIPOS A FACTURAS DE PROVEEDOR
# ============================================================

@transaction.atomic
def apply_purchase_payment_advance(
    payment,
    due_date,
    amount,
):
    """
    Aplica un anticipo ya contabilizado a una factura de proveedor.

    No genera otro movimiento bancario/caja.

    Asiento:
        Debe 4000 - Proveedores.
        Haber 407 - Anticipos a proveedores.
    """
    from apps.accounting.models import Account, Journal
    from apps.accounting.services import (
        create_journal_entry,
        post_journal_entry,
    )

    from .models import PurchasePaymentAllocation

    payment = _get_purchase_payment(
        payment,
        lock=True,
    )

    if payment.status != "posted":
        raise ValidationError(
            "Solo se pueden aplicar anticipos de pagos contabilizados."
        )

    if not payment.journal_entry_id:
        raise ValidationError(
            "El pago no tiene un asiento contable asociado."
        )

    if not payment.journal_entry.posted:
        raise ValidationError(
            "El asiento original del pago no está contabilizado."
        )

    due_date = _get_purchase_due_date(
        due_date,
        lock=True,
    )

    _validate_purchase_payment_due_date(
        payment,
        due_date,
    )

    amount = _positive_money(
        amount,
        "importe de la aplicación del anticipo",
    )

    available_advance = get_purchase_payment_unallocated_amount(
        payment,
    )

    if amount > available_advance:
        raise ValidationError(
            "El importe supera el anticipo disponible. "
            f"Disponible: {available_advance:.2f}."
        )

    available_due = get_purchase_due_date_available_amount(
        due_date,
    )

    if amount > available_due:
        raise ValidationError(
            "El importe supera el saldo pendiente del vencimiento. "
            f"Disponible: {available_due:.2f}."
        )

    if PurchasePaymentAllocation.objects.filter(
        payment=payment,
        due_date=due_date,
    ).exists():
        raise ValidationError(
            "Este pago ya tiene una asignación para ese vencimiento. "
            "No se puede crear otra aplicación independiente."
        )

    journal = Journal.objects.filter(
        company=payment.company,
        code="GEN",
        journal_type="general",
        active=True,
    ).first()

    if not journal:
        raise ValidationError(
            "No existe un diario general GEN activo para esta empresa."
        )

    supplier_account = Account.objects.filter(
        company=payment.company,
        code="4000",
        active=True,
        is_group=False,
    ).first()

    if not supplier_account:
        raise ValidationError(
            "No existe una cuenta 4000 activa para proveedores."
        )

    advance_account = Account.objects.filter(
        company=payment.company,
        code="407",
        active=True,
        is_group=False,
    ).first()

    if not advance_account:
        raise ValidationError(
            "No existe una cuenta 407 activa para anticipos a proveedores."
        )

    entry = create_journal_entry(
        company=payment.company,
        journal=journal,
        entry_date=timezone.localdate(),
        description=(
            f"Aplicación anticipo {payment.number} "
            f"a factura {due_date.invoice.number}"
        ),
        source_type="purchase_payment_advance",
        source_id=None,
        external_reference=(
            f"Pago {payment.number} | Vencimiento {due_date.pk}"
        ),
        lines=[
            {
                "account": supplier_account,
                "debit": amount,
                "credit": ZERO,
                "contact": payment.supplier,
            },
            {
                "account": advance_account,
                "debit": ZERO,
                "credit": amount,
                "contact": payment.supplier,
            },
        ],
    )

    entry = post_journal_entry(entry)

    allocation = PurchasePaymentAllocation(
        payment=payment,
        due_date=due_date,
        amount=amount,
        application_entry=entry,
    )

    allocation.save()

    due_date.amount_paid = _money(
        due_date.amount_paid + amount
    )

    due_date.save(
        update_fields=[
            "amount_paid",
        ],
    )

    return allocation
