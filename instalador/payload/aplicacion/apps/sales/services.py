
from datetime import timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum

from apps.accounts.document_services import get_next_document_number
from apps.accounts.permissions import has_company_permission
from apps.contacts.models import Contact, ContactPerson, PaymentTerm
from apps.catalog.models import Product

from .models import (
    SalesDocument,
    SalesLine,
    SalesPaymentTermChange,
)


# ============================================================
# CONSTANTES
# ============================================================

ZERO = Decimal("0")
ONE_HUNDRED = Decimal("100")
MONEY_PLACES = Decimal("0.01")
QUANTITY_PLACES = Decimal("0.001")

DOCUMENT_SEQUENCE_TYPES = {
    "quote": "sales_quote",
    "order": "sales_order",
    "delivery": "sales_delivery",
    "invoice": "sales_invoice",
}

DOCUMENT_CONVERSIONS = {
    "quote": {"order"},
    "order": {"delivery", "invoice"},
    "delivery": {"invoice"},
}

ALLOWED_LINE_FIELDS = {
    "product",
    "product_sku",
    "description",
    "unit",
    "quantity",
    "unit_price",
    "discount_percent",
    "vat_rate",
    "position",
}

RESERVATION_STATUSES = [
    "draft",
    "sent",
    "confirmed",
    "accepted",
    "delivered",
    "issued",
    "posted",
]

CONVERSION_SOURCE_STATUSES = {
    "quote": {"accepted", "confirmed"},
    "order": {"confirmed"},
    "delivery": {"delivered"},
}


# ============================================================
# FUNCIONES AUXILIARES
# ============================================================

def _decimal(value, field_name):
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError({
            field_name: "Introduce un valor numérico válido."
        })

    if not result.is_finite():
        raise ValidationError({
            field_name: "Introduce un valor numérico válido."
        })

    return result


def _validate_quantity_decimals(quantity):
    normalized = quantity.normalize()

    if normalized.as_tuple().exponent < -3:
        raise ValidationError({
            "quantity": (
                "La cantidad admite como máximo tres decimales."
            )
        })


def _normalise_quantity(quantity):
    quantity = _decimal(quantity, "quantity")

    if quantity <= ZERO:
        raise ValidationError({
            "quantity": "La cantidad debe ser mayor que cero."
        })

    _validate_quantity_decimals(quantity)

    return quantity.quantize(QUANTITY_PLACES)


def _money(value):
    return value.quantize(
        MONEY_PLACES,
        rounding=ROUND_HALF_UP,
    )


def _require_company(company):
    if company is None or company.pk is None:
        raise ValidationError(
            "Debes indicar una empresa guardada."
        )

    if not company.active:
        raise ValidationError(
            "La empresa debe estar activa."
        )


def _get_customer(company, customer):
    if customer is None:
        raise ValidationError({
            "customer": "Debes seleccionar un cliente."
        })

    customer_id = getattr(customer, "pk", customer)

    contact = Contact.objects.filter(
        pk=customer_id,
        company=company,
        contact_type__in=[
            Contact.CUSTOMER,
            Contact.BOTH,
        ],
        active=True,
    ).first()

    if contact is None:
        raise ValidationError({
            "customer": (
                "El cliente no existe, está inactivo "
                "o no pertenece a la empresa activa."
            )
        })

    return contact


def _get_document(company, document):
    if document is None:
        raise ValidationError("Debes indicar un documento.")

    document_id = getattr(document, "pk", document)

    result = SalesDocument.objects.filter(
        pk=document_id,
        company=company,
    ).first()

    if result is None:
        raise ValidationError(
            "El documento no existe en la empresa activa."
        )

    return result


def _get_document_by_id(document_id):
    document = (
        SalesDocument.objects
        .filter(pk=document_id)
        .select_related("company", "customer", "source_document")
        .first()
    )

    if document is None:
        raise ValidationError("El documento indicado no existe.")

    return document


def _lock_document_for_change(document):
    document_id = getattr(document, "pk", document)

    source_document_id = (
        SalesDocument.objects
        .filter(pk=document_id)
        .values_list("source_document_id", flat=True)
        .first()
    )

    if source_document_id is None and not SalesDocument.objects.filter(
        pk=document_id
    ).exists():
        raise ValidationError("El documento no existe.")

    if source_document_id is not None:
        SalesDocument.objects.select_for_update().get(
            pk=source_document_id
        )

    try:
        return (
            SalesDocument.objects
            .select_for_update()
            .select_related("company", "customer", "source_document")
            .get(pk=document_id)
        )
    except SalesDocument.DoesNotExist:
        raise ValidationError("El documento no existe.")


def _lock_source_document(source_document):
    source_id = getattr(source_document, "pk", source_document)

    try:
        return (
            SalesDocument.objects
            .select_for_update()
            .select_related("company", "customer")
            .get(pk=source_id)
        )
    except SalesDocument.DoesNotExist:
        raise ValidationError(
            "El documento de origen no existe."
        )


# ============================================================
# COPIAS HISTÓRICAS
# ============================================================

def _copy_customer_snapshot(document, customer):
    document.contact_name = customer.name
    document.contact_legal_name = customer.legal_name
    document.contact_tax_id = customer.tax_id

    document.contact_address = (
        customer.billing_address or customer.address
    )

    document.contact_postal_code = (
        customer.billing_postal_code or customer.postal_code
    )

    document.contact_city = (
        customer.billing_city or customer.city
    )

    document.contact_province = (
        customer.billing_province or customer.province
    )

    document.contact_country = (
        customer.billing_country or customer.country
    )

    document.contact_email = customer.email
    document.contact_phone = customer.phone

    document.payment_method = customer.payment_method
    document.payment_term_days = customer.payment_term_days

    # Condición de pago del cliente.
    # Se conserva también el nombre como copia histórica.
    document.payment_term = customer.payment_term
    document.payment_term_name = (
        customer.payment_term.name
        if customer.payment_term_id
        else ""
    )


def _copy_contact_person_snapshot(document, contact, contact_person):
    """
    Copia el interlocutor seleccionado y sus datos históricos.

    Para documentos nuevos solo permite interlocutores activos
    que pertenezcan al cliente indicado.
    """
    if contact_person is None:
        document.contact_person = None
        document.contact_person_name = ""
        document.contact_person_position = ""
        document.contact_person_department = ""
        document.contact_person_email = ""
        document.contact_person_phone = ""
        document.contact_person_mobile = ""
        return

    person_id = getattr(contact_person, "pk", contact_person)

    person = ContactPerson.objects.filter(
        pk=person_id,
        contact=contact,
        contact__company=contact.company,
        active=True,
    ).first()

    if person is None:
        raise ValidationError({
            "contact_person": (
                "El interlocutor no existe, está inactivo "
                "o no pertenece al cliente seleccionado."
            )
        })

    document.contact_person = person
    document.contact_person_name = person.name
    document.contact_person_position = person.position
    document.contact_person_department = person.department
    document.contact_person_email = person.email
    document.contact_person_phone = person.phone
    document.contact_person_mobile = person.mobile


def _copy_document_snapshot(target, source):
    """
    Copia los datos históricos del documento de origen.

    Se conservan la condición de pago y su nombre histórico,
    aunque posteriormente la condición se desactive o cambie
    en la ficha del cliente.
    """
    fields = (
        "contact_name",
        "contact_legal_name",
        "contact_tax_id",
        "contact_address",
        "contact_postal_code",
        "contact_city",
        "contact_province",
        "contact_country",
        "contact_email",
        "contact_phone",
        "payment_method",
        "payment_term_days",
        "payment_term_name",
        "contact_person_name",
        "contact_person_position",
        "contact_person_department",
        "contact_person_email",
        "contact_person_phone",
        "contact_person_mobile",
    )

    for field in fields:
        setattr(target, field, getattr(source, field))

    target.contact_person_id = source.contact_person_id
    target.payment_term_id = source.payment_term_id


# ============================================================
# CAMBIO EXCEPCIONAL DE CONDICIÓN DE PAGO
# ============================================================

@transaction.atomic
def change_sales_document_payment_term(
    document,
    payment_term,
    reason,
    request,
):
    """
    Cambia excepcionalmente la condición de pago de una factura.

    Requisitos:
    - Permiso sales.override_payment_terms.
    - Factura de la empresa activa.
    - Factura en borrador o emitida.
    - Condición activa de la misma empresa.
    - Motivo obligatorio.

    Registra el cambio en SalesPaymentTermChange.
    No modifica facturas contabilizadas ni sus vencimientos.
    """

    company = getattr(request, "current_company", None)

    _require_company(company)

    if not has_company_permission(
        request,
        "sales.override_payment_terms",
    ):
        raise ValidationError(
            "No tienes permiso para modificar excepcionalmente "
            "las condiciones de pago."
        )

    if not request.user.is_authenticated:
        raise ValidationError(
            "Debes iniciar sesión para realizar esta operación."
        )

    document_id = getattr(document, "pk", document)
    document = _lock_document_for_change(document_id)

    if document.company_id != company.pk:
        raise ValidationError(
            "La factura no pertenece a la empresa activa."
        )

    if document.document_type != "invoice":
        raise ValidationError(
            "Solo se puede modificar la condición de pago "
            "de una factura."
        )

    if document.status not in ("draft", "issued"):
        raise ValidationError(
            "Solo se puede cambiar la condición de pago "
            "de una factura en borrador o emitida. "
            "Las facturas contabilizadas o anuladas están bloqueadas."
        )

    reason = (reason or "").strip()

    if not reason:
        raise ValidationError({
            "reason": "Debes indicar el motivo del cambio."
        })

    payment_term_id = getattr(payment_term, "pk", payment_term)

    if not payment_term_id:
        raise ValidationError(
            "Debes seleccionar una condición de pago."
        )

    try:
        new_term = (
            PaymentTerm.objects
            .select_for_update()
            .get(
                pk=payment_term_id,
                company=company,
                active=True,
            )
        )
    except PaymentTerm.DoesNotExist:
        raise ValidationError(
            "La condición de pago no existe, está inactiva "
            "o no pertenece a la empresa activa."
        )

    previous_term_id = document.payment_term_id
    previous_term_name = document.payment_term_name or ""

    if previous_term_id == new_term.pk:
        raise ValidationError(
            "La factura ya tiene asignada esa condición de pago."
        )

    previous_term = None

    if previous_term_id:
        previous_term = PaymentTerm.objects.filter(
            pk=previous_term_id,
            company=company,
        ).first()

    document.payment_term = new_term
    document.payment_term_name = new_term.name

    document.save(update_fields=[
        "payment_term",
        "payment_term_name",
        "updated_at",
    ])

    SalesPaymentTermChange.objects.create(
        company=company,
        document=document,
        previous_payment_term=previous_term,
        new_payment_term=new_term,
        previous_payment_term_name=previous_term_name,
        new_payment_term_name=new_term.name,
        reason=reason,
        changed_by=request.user,
    )

    return document


# ============================================================
# PRODUCTOS
# ============================================================

def _populate_line_from_product(line, product):
    line.product = product
    line.product_sku = product.sku
    line.description = product.name
    line.unit = product.unit
    line.unit_price = product.sale_price
    line.discount_percent = product.discount_percent
    line.vat_rate = product.sale_vat_rate


def _get_product(company, product):
    if product is None:
        return None

    product_id = getattr(product, "pk", product)

    result = Product.objects.filter(
        pk=product_id,
        company=company,
        active=True,
    ).first()

    if result is None:
        raise ValidationError({
            "product": (
                "El producto no existe, está inactivo "
                "o no pertenece a la empresa del documento."
            )
        })

    return result


# ============================================================
# VALIDACIÓN Y CÁLCULO DE LÍNEAS
# ============================================================

def _validate_line_values(line):
    quantity = _decimal(line.quantity, "quantity")
    unit_price = _decimal(line.unit_price, "unit_price")
    discount = _decimal(
        line.discount_percent,
        "discount_percent",
    )
    vat = _decimal(line.vat_rate, "vat_rate")

    if quantity <= ZERO:
        raise ValidationError({
            "quantity": "La cantidad debe ser mayor que cero."
        })

    _validate_quantity_decimals(quantity)

    if unit_price < ZERO:
        raise ValidationError({
            "unit_price": "El precio no puede ser negativo."
        })

    if discount < ZERO or discount > ONE_HUNDRED:
        raise ValidationError({
            "discount_percent": (
                "El descuento debe estar entre 0 y 100."
            )
        })

    if vat < ZERO or vat > ONE_HUNDRED:
        raise ValidationError({
            "vat_rate": "El IVA debe estar entre 0 y 100."
        })

    line.quantity = quantity.quantize(QUANTITY_PLACES)
    line.unit_price = unit_price
    line.discount_percent = discount
    line.vat_rate = vat


def _calculate_line(line):
    _validate_line_values(line)

    gross = _money(line.quantity * line.unit_price)

    discount_amount = _money(
        gross * line.discount_percent / ONE_HUNDRED
    )

    net = _money(gross - discount_amount)
    tax = _money(net * line.vat_rate / ONE_HUNDRED)

    line.discount_amount = discount_amount
    line.net_total = net
    line.tax_total = tax
    line.line_total = _money(net + tax)

    return line


# ============================================================
# CONTROL DE CANTIDADES RESERVADAS
# ============================================================

def _get_sales_line_quantity(
    source_line,
    target_type,
    exclude_line_id=None,
):
    queryset = SalesLine.objects.filter(
        source_line_id=source_line.pk,
        document__document_type=target_type,
        document__status__in=RESERVATION_STATUSES,
    )

    if exclude_line_id is not None:
        queryset = queryset.exclude(pk=exclude_line_id)

    direct_quantity = (
        queryset.aggregate(total=Sum("quantity"))["total"] or ZERO
    )

    indirect_quantity = ZERO

    if (
        source_line.document.document_type == "order"
        and target_type == "invoice"
    ):
        indirect_queryset = SalesLine.objects.filter(
            source_line__source_line_id=source_line.pk,
            document__document_type="invoice",
            document__status__in=RESERVATION_STATUSES,
        )

        if exclude_line_id is not None:
            indirect_queryset = indirect_queryset.exclude(
                pk=exclude_line_id
            )

        indirect_quantity = (
            indirect_queryset.aggregate(
                total=Sum("quantity")
            )["total"] or ZERO
        )

    return direct_quantity + indirect_quantity


def get_sales_line_reserved_quantity(
    source_line,
    exclude_line_id=None,
    target_type=None,
):
    source_type = source_line.document.document_type

    if target_type is None:
        if source_type == "order":
            delivered = _get_sales_line_quantity(
                source_line,
                "delivery",
                exclude_line_id,
            )

            invoiced = _get_sales_line_quantity(
                source_line,
                "invoice",
                exclude_line_id,
            )

            return max(delivered, invoiced)

        if source_type == "quote":
            target_type = "order"

        elif source_type == "delivery":
            target_type = "invoice"

        else:
            return ZERO

    return _get_sales_line_quantity(
        source_line,
        target_type,
        exclude_line_id,
    )


def get_sales_line_pending_quantity(source_line, target_type=None):
    reserved = get_sales_line_reserved_quantity(
        source_line,
        target_type=target_type,
    )

    pending = source_line.quantity - reserved

    return max(pending, ZERO)


def _validate_source_line_for_document(
    document,
    source_line,
    quantity,
    exclude_line_id=None,
):
    if document.source_document_id is None:
        if source_line is not None:
            raise ValidationError({
                "source_line": (
                    "Un documento sin origen no puede utilizar "
                    "líneas de origen."
                )
            })
        return

    if source_line is None:
        raise ValidationError({
            "source_line": (
                "Debes seleccionar la línea del documento de origen."
            )
        })

    if source_line.document_id != document.source_document_id:
        raise ValidationError({
            "source_line": (
                "La línea seleccionada no pertenece al documento "
                "de origen."
            )
        })

    if source_line.document.company_id != document.company_id:
        raise ValidationError({
            "source_line": (
                "La línea de origen pertenece a otra empresa."
            )
        })

    allowed_targets = DOCUMENT_CONVERSIONS.get(
        source_line.document.document_type,
        set(),
    )

    if document.document_type not in allowed_targets:
        raise ValidationError({
            "source_line": (
                "La relación entre documentos no es válida."
            )
        })

    reserved = get_sales_line_reserved_quantity(
        source_line,
        exclude_line_id=exclude_line_id,
        target_type=document.document_type,
    )

    available = source_line.quantity - reserved

    if quantity > available:
        raise ValidationError({
            "quantity": (
                f"La cantidad supera la disponible. "
                f"Cantidad de origen: {source_line.quantity}. "
                f"Reservada: {reserved}. "
                f"Disponible: {max(available, ZERO)}."
            )
        })


def _get_reserved_quantities(source_lines, target_type):
    return {
        line.pk: get_sales_line_reserved_quantity(
            line,
            target_type=target_type,
        )
        for line in source_lines
    }


# ============================================================
# RECALCULAR DOCUMENTOS
# ============================================================

@transaction.atomic
def recalculate_sales_document(document):
    document = _lock_document_for_change(document)

    lines = list(
        document.lines.all().order_by("position", "id")
    )

    net_total = ZERO
    discount_total = ZERO
    tax_total = ZERO

    for line in lines:
        _calculate_line(line)

        line.save(update_fields=[
            "quantity",
            "unit_price",
            "discount_percent",
            "discount_amount",
            "net_total",
            "tax_total",
            "line_total",
            "updated_at",
        ])

        net_total += line.net_total
        discount_total += line.discount_amount
        tax_total += line.tax_total

    document.net_total = _money(net_total)
    document.discount_total = _money(discount_total)
    document.tax_total = _money(tax_total)
    document.total = _money(
        document.net_total + document.tax_total
    )

    document.save(update_fields=[
        "net_total",
        "discount_total",
        "tax_total",
        "total",
        "updated_at",
    ])

    return document


# ============================================================
# CREAR DOCUMENTOS
# ============================================================

@transaction.atomic
def create_sales_document(
    company,
    customer,
    document_type,
    document_date,
    due_date=None,
    external_reference="",
    notes="",
    contact_person=None,
):
    _require_company(company)

    if document_type not in DOCUMENT_SEQUENCE_TYPES:
        raise ValidationError({
            "document_type": "Tipo de documento no válido."
        })

    if document_date is None:
        raise ValidationError({
            "document_date": (
                "Debes indicar la fecha del documento."
            )
        })

    customer = _get_customer(company, customer)

    if due_date is None and customer.payment_term_days:
        due_date = document_date + timedelta(
            days=customer.payment_term_days
        )

    number = get_next_document_number(
        company=company,
        document_type=DOCUMENT_SEQUENCE_TYPES[document_type],
        document_date=document_date,
    )

    document = SalesDocument(
        company=company,
        customer=customer,
        document_type=document_type,
        number=number,
        document_date=document_date,
        due_date=due_date,
        external_reference=external_reference or "",
        notes=notes or "",
        status="draft",
    )

    _copy_customer_snapshot(document, customer)

    _copy_contact_person_snapshot(
        document,
        customer,
        contact_person,
    )

    document.save()

    return document


# ============================================================
# AÑADIR LÍNEAS
# ============================================================

@transaction.atomic
def add_sales_line(
    document,
    product=None,
    description="",
    quantity=1,
    unit_price=None,
    discount_percent=None,
    vat_rate=None,
    unit=None,
    product_sku=None,
    position=None,
    source_line=None,
):
    document = _lock_document_for_change(document)

    if document.status != "draft":
        raise ValidationError(
            "Solo se pueden modificar líneas de documentos en borrador."
        )

    line = SalesLine(document=document)

    product = _get_product(document.company, product)

    if product is not None:
        _populate_line_from_product(line, product)

    if description:
        line.description = description

    if product is None and not description:
        raise ValidationError({
            "description": (
                "Las líneas manuales necesitan una descripción."
            )
        })

    if unit is not None:
        line.unit = unit

    if product_sku is not None:
        line.product_sku = product_sku

    if unit_price is not None:
        line.unit_price = unit_price

    if discount_percent is not None:
        line.discount_percent = discount_percent

    if vat_rate is not None:
        line.vat_rate = vat_rate

    line.quantity = _normalise_quantity(quantity)

    if document.source_document_id:
        source_line_id = getattr(source_line, "pk", source_line)

        source_line_obj = (
            SalesLine.objects
            .select_related("document")
            .filter(pk=source_line_id)
            .first()
        )

        _validate_source_line_for_document(
            document,
            source_line_obj,
            line.quantity,
        )

        line.source_line = source_line_obj

    elif source_line is not None:
        raise ValidationError({
            "source_line": (
                "Este documento no admite líneas de origen."
            )
        })

    if position is None:
        last_position = (
            document.lines.order_by("-position")
            .values_list("position", flat=True)
            .first()
        )

        line.position = (
            0 if last_position is None else last_position + 1
        )
    else:
        line.position = position

    _calculate_line(line)
    line.save()

    recalculate_sales_document(document)

    return line


# ============================================================
# MODIFICAR LÍNEAS
# ============================================================

@transaction.atomic
def update_sales_line(line, **changes):
    line_id = getattr(line, "pk", line)

    initial = (
        SalesLine.objects
        .filter(pk=line_id)
        .values("document_id")
        .first()
    )

    if initial is None:
        raise ValidationError("La línea no existe.")

    document = _lock_document_for_change(initial["document_id"])

    line = (
        SalesLine.objects
        .select_for_update()
        .select_related("source_line", "source_line__document")
        .get(pk=line_id, document=document)
    )

    if document.status != "draft":
        raise ValidationError(
            "Solo se pueden modificar líneas de documentos en borrador."
        )

    unknown_fields = set(changes) - ALLOWED_LINE_FIELDS

    if unknown_fields:
        raise ValidationError(
            "Campos de línea no permitidos: "
            + ", ".join(sorted(unknown_fields))
        )

    if "product" in changes:
        product_value = changes.pop("product")
        product = _get_product(document.company, product_value)

        if product is None:
            line.product = None
        else:
            _populate_line_from_product(line, product)

    for field, value in changes.items():
        setattr(line, field, value)

    line.document = document

    _calculate_line(line)

    if document.source_document_id:
        _validate_source_line_for_document(
            document,
            line.source_line,
            line.quantity,
            exclude_line_id=line.pk,
        )

    elif line.source_line_id:
        raise ValidationError({
            "source_line": "La línea no puede tener un origen."
        })

    reserved_by_children = get_sales_line_reserved_quantity(line)

    if line.quantity < reserved_by_children:
        raise ValidationError({
            "quantity": (
                f"No puedes reducir la cantidad a {line.quantity}. "
                f"Ya existen {reserved_by_children} unidades "
                "reservadas en documentos derivados."
            )
        })

    line.save()
    recalculate_sales_document(document)

    return line


# ============================================================
# ELIMINAR LÍNEAS
# ============================================================

@transaction.atomic
def delete_sales_line(line):
    line_id = getattr(line, "pk", line)

    initial = (
        SalesLine.objects
        .filter(pk=line_id)
        .values("document_id")
        .first()
    )

    if initial is None:
        raise ValidationError("La línea no existe.")

    document = _lock_document_for_change(initial["document_id"])

    line = (
        SalesLine.objects
        .select_for_update()
        .get(pk=line_id, document=document)
    )

    if document.status != "draft":
        raise ValidationError(
            "Solo se pueden eliminar líneas de documentos en borrador."
        )

    if line.derived_lines.filter(
        document__status__in=RESERVATION_STATUSES
    ).exists():
        raise ValidationError(
            "No se puede eliminar una línea que tiene cantidades "
            "reservadas en documentos derivados."
        )

    line.delete()

    return recalculate_sales_document(document)


# ============================================================
# CAMBIAR ESTADO
# ============================================================

@transaction.atomic
def set_sales_document_status(document, new_status):
    document = _lock_document_for_change(document)

    transitions = {
        "quote": {
            "draft": {"sent", "cancelled"},
            "sent": {"accepted", "confirmed", "rejected", "cancelled"},
            "accepted": {"cancelled"},
            "confirmed": {"cancelled"},
            "rejected": set(),
        },
        "order": {
            "draft": {"sent", "confirmed", "cancelled"},
            "sent": {"confirmed", "cancelled"},
            "confirmed": {"cancelled"},
        },
        "delivery": {
            "draft": {"delivered", "cancelled"},
            "delivered": {"cancelled"},
        },
        "invoice": {
            "draft": {"issued", "cancelled"},
            "issued": {"cancelled"},
            "posted": set(),
            "cancelled": set(),
        },
    }

    allowed = transitions.get(
        document.document_type,
        {},
    ).get(document.status, set())

    if new_status not in allowed:
        raise ValidationError({
            "status": (
                f"No se permite pasar de "
                f"'{document.get_status_display()}' "
                f"a '{new_status}' para este documento."
            )
        })

    if new_status in {
        "sent",
        "accepted",
        "confirmed",
        "delivered",
        "issued",
    }:
        if not document.lines.exists():
            raise ValidationError(
                "No se puede avanzar un documento sin líneas."
            )

    if new_status == "posted":
        raise ValidationError(
            "La contabilización debe realizarse mediante "
            "el servicio contable de facturas de venta."
        )

    if new_status == "cancelled":
        has_active_children = document.derived_documents.filter(
            status__in=RESERVATION_STATUSES
        ).exists()

        if has_active_children:
            raise ValidationError(
                "No se puede anular este documento porque tiene "
                "documentos derivados activos. Anula primero "
                "los documentos derivados."
            )

    document.status = new_status
    document.save(update_fields=[
        "status",
        "updated_at",
    ])

    return document


# ============================================================
# NORMALIZAR LÍNEAS SOLICITADAS PARA UNA CONVERSIÓN
# ============================================================

def _normalise_conversion_lines(
    requested_lines,
    source_lines,
    reserved_quantities,
):
    source_by_id = {
        line.pk: line
        for line in source_lines
    }

    if requested_lines is None:
        result = []

        for source_line in source_lines:
            reserved = reserved_quantities.get(
                source_line.pk,
                ZERO,
            )

            available = source_line.quantity - reserved

            if available > ZERO:
                result.append((
                    source_line,
                    _normalise_quantity(available),
                ))

        if not result:
            raise ValidationError(
                "No quedan cantidades pendientes para convertir."
            )

        return result

    entries = []

    if isinstance(requested_lines, dict):
        for source_line_id, quantity in requested_lines.items():
            if isinstance(quantity, dict):
                quantity = quantity.get("quantity")

            entries.append((source_line_id, quantity))

    elif isinstance(requested_lines, (list, tuple)):
        for item in requested_lines:
            if not isinstance(item, dict):
                raise ValidationError(
                    "Cada línea de conversión debe ser un diccionario."
                )

            source_line_value = item.get("source_line")

            source_line_id = getattr(
                source_line_value,
                "pk",
                source_line_value,
            )

            entries.append((
                source_line_id,
                item.get("quantity"),
            ))

    else:
        raise ValidationError(
            "El formato de las líneas de conversión no es válido."
        )

    result = []
    used_ids = set()

    for source_line_id, raw_quantity in entries:
        try:
            source_line_id = int(source_line_id)
        except (TypeError, ValueError):
            raise ValidationError(
                "Una línea de origen seleccionada no es válida."
            )

        if source_line_id in used_ids:
            raise ValidationError(
                "No puedes incluir dos veces la misma línea de origen."
            )

        used_ids.add(source_line_id)

        source_line = source_by_id.get(source_line_id)

        if source_line is None:
            raise ValidationError(
                "Una línea seleccionada no pertenece "
                "al documento de origen."
            )

        quantity = _normalise_quantity(raw_quantity)

        reserved = reserved_quantities.get(
            source_line.pk,
            ZERO,
        )

        available = source_line.quantity - reserved

        if quantity > available:
            raise ValidationError({
                "quantity": (
                    f"La línea {source_line.description} tiene "
                    f"{max(available, ZERO)} unidades disponibles, "
                    f"pero se han solicitado {quantity}."
                )
            })

        result.append((source_line, quantity))

    if not result:
        raise ValidationError(
            "Debes seleccionar al menos una línea "
            "con cantidad pendiente."
        )

    return result


# ============================================================
# CONVERTIR DOCUMENTOS: TOTAL O PARCIAL
# ============================================================

@transaction.atomic
def convert_sales_document(
    source_document,
    target_type=None,
    document_date=None,
    lines=None,
):
    source = _lock_source_document(source_document)

    allowed_targets = DOCUMENT_CONVERSIONS.get(
        source.document_type,
        set(),
    )

    if not allowed_targets:
        raise ValidationError(
            "Este tipo de documento no admite conversiones."
        )

    if target_type is None:
        if source.document_type == "order":
            target_type = "delivery"
        elif len(allowed_targets) == 1:
            target_type = next(iter(allowed_targets))
        else:
            raise ValidationError(
                "Debes indicar el tipo de documento de destino."
            )

    if target_type not in allowed_targets:
        raise ValidationError(
            "La conversión solicitada no está permitida."
        )

    allowed_source_statuses = CONVERSION_SOURCE_STATUSES.get(
        source.document_type,
        set(),
    )

    if source.status not in allowed_source_statuses:
        raise ValidationError(
            "El documento de origen no tiene un estado válido "
            "para realizar esta conversión."
        )

    if document_date is None:
        document_date = source.document_date

    source_lines = list(
        SalesLine.objects
        .select_for_update()
        .filter(document=source)
        .select_related("product")
        .order_by("position", "id")
    )

    if not source_lines:
        raise ValidationError(
            "No se puede convertir un documento sin líneas."
        )

    reserved_quantities = _get_reserved_quantities(
        source_lines,
        target_type,
    )

    selected_lines = _normalise_conversion_lines(
        requested_lines=lines,
        source_lines=source_lines,
        reserved_quantities=reserved_quantities,
    )

    target = create_sales_document(
        company=source.company,
        customer=source.customer,
        document_type=target_type,
        document_date=document_date,
        due_date=source.due_date,
        external_reference=source.external_reference,
        notes=source.notes,
    )

    target.source_document = source
    _copy_document_snapshot(target, source)
    target.save()

    for position, (source_line, quantity) in enumerate(
        selected_lines
    ):
        line = SalesLine(
            document=target,
            source_line=source_line,
            product=source_line.product,
            product_sku=source_line.product_sku,
            description=source_line.description,
            unit=source_line.unit,
            quantity=_normalise_quantity(quantity),
            unit_price=source_line.unit_price,
            discount_percent=source_line.discount_percent,
            vat_rate=source_line.vat_rate,
            position=position,
        )

        _calculate_line(line)
        line.save()

    recalculate_sales_document(target)

    return target
