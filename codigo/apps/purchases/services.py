
from datetime import timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum

from apps.accounts.document_services import get_next_document_number
from apps.contacts.models import Contact, ContactPerson, PaymentTerm
from apps.catalog.models import Product

from .models import (
    PurchaseDocument,
    PurchaseLine,
    SOURCE_DOCUMENT_TYPES,
)


# ============================================================
# CONSTANTES
# ============================================================

ZERO = Decimal("0")
ONE_HUNDRED = Decimal("100")
MONEY_PLACES = Decimal("0.01")
QUANTITY_PLACES = Decimal("0.001")

DOCUMENT_SEQUENCE_TYPES = {
    "quote": "purchase_quote",
    "order": "purchase_order",
    "receipt": "purchase_receipt",
    "bill": "purchase_bill",
}

DOCUMENT_CONVERSIONS = {
    "quote": ("order",),
    "order": ("receipt", "bill"),
    "receipt": ("bill",),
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
    "received",
    "posted",
]

CONVERSION_SOURCE_STATUSES = {
    "quote": {"sent", "confirmed"},
    "order": {"sent", "confirmed"},
    "receipt": {"received"},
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


def _get_supplier(company, supplier):
    if supplier is None:
        raise ValidationError({
            "supplier": "Debes seleccionar un proveedor."
        })

    supplier_id = getattr(supplier, "pk", supplier)

    contact = Contact.objects.filter(
        pk=supplier_id,
        company=company,
        contact_type__in=[
            Contact.SUPPLIER,
            Contact.BOTH,
        ],
        active=True,
    ).first()

    if contact is None:
        raise ValidationError({
            "supplier": (
                "El proveedor no existe, está inactivo "
                "o no pertenece a la empresa activa."
            )
        })

    return contact


def _get_payment_term(company, payment_term):
    """
    Obtiene una condición de pago activa de la empresa indicada.

    Acepta tanto una instancia de PaymentTerm como su identificador.
    """

    if payment_term in (None, ""):
        return None

    payment_term_id = getattr(
        payment_term,
        "pk",
        payment_term,
    )

    term = PaymentTerm.objects.filter(
        pk=payment_term_id,
        company=company,
        active=True,
    ).first()

    if term is None:
        raise ValidationError({
            "payment_term": (
                "La condición de pago no existe, está inactiva "
                "o no pertenece a la empresa activa."
            )
        })

    return term


def _get_document(company, document):
    if document is None:
        raise ValidationError("Debes indicar un documento.")

    document_id = getattr(document, "pk", document)

    result = PurchaseDocument.objects.filter(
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
        PurchaseDocument.objects
        .filter(pk=document_id)
        .select_related("company", "supplier", "source_document")
        .first()
    )

    if document is None:
        raise ValidationError("El documento indicado no existe.")

    return document


def _lock_document_for_change(document):
    document_id = getattr(document, "pk", document)

    source_document_id = (
        PurchaseDocument.objects
        .filter(pk=document_id)
        .values_list("source_document_id", flat=True)
        .first()
    )

    if source_document_id is None and not PurchaseDocument.objects.filter(
        pk=document_id
    ).exists():
        raise ValidationError("El documento no existe.")

    if source_document_id is not None:
        PurchaseDocument.objects.select_for_update().get(
            pk=source_document_id
        )

    try:
        return (
            PurchaseDocument.objects
            .select_for_update()
            .select_related("company", "supplier", "source_document")
            .get(pk=document_id)
        )
    except PurchaseDocument.DoesNotExist:
        raise ValidationError("El documento no existe.")


def _lock_source_document(source_document):
    source_id = getattr(source_document, "pk", source_document)

    try:
        source_info = (
            PurchaseDocument.objects
            .filter(pk=source_id)
            .values("document_type", "source_document_id")
            .first()
        )

        if source_info is None:
            raise ValidationError(
                "El documento de origen no existe."
            )

        if (
            source_info["document_type"] == "receipt"
            and source_info["source_document_id"] is not None
        ):
            PurchaseDocument.objects.select_for_update().get(
                pk=source_info["source_document_id"]
            )

        return (
            PurchaseDocument.objects
            .select_for_update()
            .select_related("company", "supplier", "source_document")
            .get(pk=source_id)
        )

    except PurchaseDocument.DoesNotExist:
        raise ValidationError(
            "El documento de origen no existe."
        )


def _copy_supplier_snapshot(document, supplier):
    document.contact_name = supplier.name
    document.contact_legal_name = supplier.legal_name
    document.contact_tax_id = supplier.tax_id

    document.contact_address = (
        supplier.billing_address or supplier.address
    )

    document.contact_postal_code = (
        supplier.billing_postal_code or supplier.postal_code
    )

    document.contact_city = (
        supplier.billing_city or supplier.city
    )

    document.contact_province = (
        supplier.billing_province or supplier.province
    )

    document.contact_country = (
        supplier.billing_country or supplier.country
    )

    document.contact_email = supplier.email
    document.contact_phone = supplier.phone

    document.payment_method = supplier.payment_method
    document.payment_term_days = supplier.payment_term_days

    document.payment_term = supplier.payment_term
    document.payment_term_name = (
        supplier.payment_term.name
        if supplier.payment_term_id
        else ""
    )


def _copy_contact_person_snapshot(document, supplier, contact_person):
    """
    Guarda el interlocutor seleccionado y una copia de sus datos.

    Solo permite seleccionar interlocutores activos que pertenezcan
    al proveedor y a la empresa del documento.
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

    contact_person_id = getattr(
        contact_person,
        "pk",
        contact_person,
    )

    person = ContactPerson.objects.filter(
        pk=contact_person_id,
        contact=supplier,
        contact__company=document.company,
        contact__active=True,
        active=True,
    ).first()

    if person is None:
        raise ValidationError({
            "contact_person": (
                "El interlocutor no existe, está inactivo "
                "o no pertenece al proveedor seleccionado."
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

    target.payment_term_id = source.payment_term_id
    target.contact_person_id = source.contact_person_id


def _populate_line_from_product(line, product):
    line.product = product
    line.product_sku = product.sku
    line.description = product.name
    line.unit = product.unit
    line.unit_price = product.purchase_price
    line.discount_percent = product.discount_percent
    line.vat_rate = product.purchase_vat_rate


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
            "discount_percent": "El descuento debe estar entre 0 y 100."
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

def _get_default_target_type(source_line):
    source_document_type = source_line.document.document_type

    conversions = DOCUMENT_CONVERSIONS.get(
        source_document_type,
        (),
    )

    if not conversions:
        return None

    return conversions[0]


def _get_bill_reserved_quantity(
    source_line,
    exclude_line_id=None,
):
    queryset = PurchaseLine.objects.filter(
        document__document_type="bill",
        document__status__in=RESERVATION_STATUSES,
    )

    if source_line.document.document_type == "receipt":
        queryset = queryset.filter(
            source_line_id=source_line.pk,
        )

    elif source_line.document.document_type == "order":
        queryset = queryset.filter(
            source_line__document__document_type="order",
        ).filter(
            source_line__document_id=source_line.document_id,
        ) | queryset.filter(
            source_line__document__document_type="receipt",
            source_line__document__source_document_id=source_line.document_id,
            source_line__source_line_id=source_line.pk,
        )

    else:
        return ZERO

    if exclude_line_id is not None:
        queryset = queryset.exclude(pk=exclude_line_id)

    result = queryset.aggregate(
        reserved=Sum("quantity")
    )["reserved"]

    return result or ZERO


def get_purchase_line_reserved_quantity(
    source_line,
    target_type=None,
    exclude_line_id=None,
):
    if target_type is None:
        target_type = _get_default_target_type(source_line)

    if target_type == "bill":
        return _get_bill_reserved_quantity(
            source_line,
            exclude_line_id=exclude_line_id,
        )

    queryset = PurchaseLine.objects.filter(
        source_line_id=source_line.pk,
        document__document_type=target_type,
        document__status__in=RESERVATION_STATUSES,
    )

    if exclude_line_id is not None:
        queryset = queryset.exclude(pk=exclude_line_id)

    result = queryset.aggregate(
        reserved=Sum("quantity")
    )["reserved"]

    return result or ZERO


def get_purchase_line_pending_quantity(
    source_line,
    target_type=None,
):
    reserved = get_purchase_line_reserved_quantity(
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

    allowed_source_types = SOURCE_DOCUMENT_TYPES.get(
        document.document_type,
        (),
    )

    if source_line.document.document_type not in allowed_source_types:
        raise ValidationError({
            "source_line": "La relación entre documentos no es válida."
        })

    reserved = get_purchase_line_reserved_quantity(
        source_line,
        target_type=document.document_type,
        exclude_line_id=exclude_line_id,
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


def _get_reserved_quantities(source_lines, target_type=None):
    if target_type is None:
        if not source_lines:
            return {}

        target_type = _get_default_target_type(source_lines[0])

    if target_type == "bill":
        return {
            line.pk: _get_bill_reserved_quantity(line)
            for line in source_lines
        }

    line_ids = [line.pk for line in source_lines]

    rows = (
        PurchaseLine.objects
        .filter(
            source_line_id__in=line_ids,
            document__document_type=target_type,
            document__status__in=RESERVATION_STATUSES,
        )
        .values("source_line_id")
        .annotate(reserved=Sum("quantity"))
    )

    return {
        row["source_line_id"]: row["reserved"] or ZERO
        for row in rows
    }


def _get_line_active_reservations(line):
    document_type = line.document.document_type

    if document_type == "quote":
        return {
            "order": get_purchase_line_reserved_quantity(
                line,
                target_type="order",
            ),
        }

    if document_type == "order":
        return {
            "receipt": get_purchase_line_reserved_quantity(
                line,
                target_type="receipt",
            ),
            "bill": get_purchase_line_reserved_quantity(
                line,
                target_type="bill",
            ),
        }

    if document_type == "receipt":
        return {
            "bill": get_purchase_line_reserved_quantity(
                line,
                target_type="bill",
            ),
        }

    return {}


# ============================================================
# RECALCULAR DOCUMENTOS
# ============================================================

@transaction.atomic
def recalculate_purchase_document(document):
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
def create_purchase_document(
    company,
    supplier,
    document_type,
    document_date,
    due_date=None,
    external_reference="",
    notes="",
    contact_person=None,
    payment_method=None,
    payment_term_days=None,
    payment_term=None,
):
    _require_company(company)

    if document_type not in DOCUMENT_SEQUENCE_TYPES:
        raise ValidationError({
            "document_type": "Tipo de documento no válido."
        })

    if document_date is None:
        raise ValidationError({
            "document_date": "Debes indicar la fecha del documento."
        })

    supplier = _get_supplier(company, supplier)

    selected_payment_term = _get_payment_term(
        company,
        payment_term,
    )

    number = get_next_document_number(
        company=company,
        document_type=DOCUMENT_SEQUENCE_TYPES[document_type],
        document_date=document_date,
    )

    document = PurchaseDocument(
        company=company,
        supplier=supplier,
        document_type=document_type,
        number=number,
        document_date=document_date,
        due_date=due_date,
        external_reference=external_reference or "",
        notes=notes or "",
        status="draft",
    )

    # Copiamos primero los datos comerciales del proveedor.
    _copy_supplier_snapshot(document, supplier)

    # Aplicamos los valores específicos del documento, si existen.
    if payment_method is not None:
        document.payment_method = payment_method

    if payment_term_days is not None:
        document.payment_term_days = payment_term_days

    if selected_payment_term is not None:
        document.payment_term = selected_payment_term
        document.payment_term_name = selected_payment_term.name

        if due_date is None:
            document.due_date = None

    # Si no hay condición de pago, mantenemos el vencimiento
    # tradicional basado en los días de pago.
    if (
        document.payment_term_id is None
        and due_date is None
        and document.payment_term_days
    ):
        document.due_date = (
            document_date
            + timedelta(days=document.payment_term_days)
        )

    _copy_contact_person_snapshot(
        document,
        supplier,
        contact_person,
    )

    document.save()

    return document


# ============================================================
# AÑADIR LÍNEAS
# ============================================================

@transaction.atomic
def add_purchase_line(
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

    line = PurchaseLine(document=document)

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
            PurchaseLine.objects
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

    recalculate_purchase_document(document)

    return line


# ============================================================
# MODIFICAR LÍNEAS
# ============================================================

@transaction.atomic
def update_purchase_line(line, **changes):
    line_id = getattr(line, "pk", line)

    initial = (
        PurchaseLine.objects
        .filter(pk=line_id)
        .values("document_id")
        .first()
    )

    if initial is None:
        raise ValidationError("La línea no existe.")

    document = _lock_document_for_change(initial["document_id"])

    line = (
        PurchaseLine.objects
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

    reservations = _get_line_active_reservations(line)

    for reservation_type, reserved_quantity in reservations.items():
        if line.quantity < reserved_quantity:
            raise ValidationError({
                "quantity": (
                    f"No puedes reducir la cantidad a {line.quantity}. "
                    f"Hay {reserved_quantity} unidades reservadas "
                    f"para {reservation_type}."
                )
            })

    line.save()
    recalculate_purchase_document(document)

    return line


# ============================================================
# ELIMINAR LÍNEAS
# ============================================================

@transaction.atomic
def delete_purchase_line(line):
    line_id = getattr(line, "pk", line)

    initial = (
        PurchaseLine.objects
        .filter(pk=line_id)
        .values("document_id")
        .first()
    )

    if initial is None:
        raise ValidationError("La línea no existe.")

    document = _lock_document_for_change(initial["document_id"])

    line = (
        PurchaseLine.objects
        .select_for_update()
        .select_related("document")
        .get(pk=line_id, document=document)
    )

    if document.status != "draft":
        raise ValidationError(
            "Solo se pueden eliminar líneas de documentos en borrador."
        )

    reservations = _get_line_active_reservations(line)

    if any(quantity > ZERO for quantity in reservations.values()):
        raise ValidationError(
            "No se puede eliminar una línea que tiene cantidades "
            "reservadas en documentos derivados activos."
        )

    line.delete()

    return recalculate_purchase_document(document)


# ============================================================
# COMPROBAR DESCENDIENTES ACTIVOS
# ============================================================

def _get_active_descendant(document):
    visited = set()
    pending_ids = [document.pk]

    while pending_ids:
        current_ids = [
            item_id
            for item_id in pending_ids
            if item_id not in visited
        ]

        if not current_ids:
            break

        visited.update(current_ids)

        children = list(
            PurchaseDocument.objects.filter(
                source_document_id__in=current_ids,
            ).values(
                "id",
                "status",
            )
        )

        for child in children:
            if child["status"] in RESERVATION_STATUSES:
                return child["id"]

            pending_ids.append(child["id"])

    return None


# ============================================================
# CAMBIAR ESTADO
# ============================================================

@transaction.atomic
def set_purchase_document_status(document, new_status):
    document = _lock_document_for_change(document)

    if (
        document.document_type == "bill"
        and document.status == "posted"
        and new_status == "cancelled"
    ):
        raise ValidationError({
            "status": (
                "No se puede anular directamente una factura "
                "contabilizada. Debe realizarse mediante un "
                "procedimiento de reversión contable."
            )
        })

    transitions = {
        "quote": {
            "draft": {"sent", "rejected", "cancelled"},
            "sent": {"confirmed", "rejected", "cancelled"},
            "confirmed": {"rejected", "cancelled"},
        },
        "order": {
            "draft": {"sent", "confirmed", "cancelled"},
            "sent": {"confirmed", "cancelled"},
            "confirmed": {"cancelled"},
        },
        "receipt": {
            "draft": {"received", "cancelled"},
            "received": {"cancelled"},
        },
        "bill": {
            "draft": {"cancelled"},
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

    if new_status in {"sent", "confirmed", "received"}:
        if not document.lines.exists():
            raise ValidationError(
                "No se puede avanzar un documento sin líneas."
            )

    if new_status == "posted":
        raise ValidationError(
            "La contabilización debe realizarse mediante "
            "el servicio contable de facturas de compra."
        )

    if new_status in {"cancelled", "rejected"}:
        active_descendant_id = _get_active_descendant(document)

        if active_descendant_id is not None:
            raise ValidationError(
                "No se puede cambiar el estado de este documento "
                "porque tiene documentos derivados activos, directos "
                "o indirectos. Anula primero los documentos derivados."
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
                "Una línea seleccionada no pertenece al documento de origen."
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
            "Debes seleccionar al menos una línea con cantidad pendiente."
        )

    return result


# ============================================================
# CONVERTIR DOCUMENTOS: TOTAL O PARCIAL
# ============================================================

@transaction.atomic
def convert_purchase_document(
    source_document,
    target_type=None,
    document_date=None,
    lines=None,
):
    source = _lock_source_document(source_document)

    allowed_targets = DOCUMENT_CONVERSIONS.get(
        source.document_type,
        (),
    )

    if not allowed_targets:
        raise ValidationError(
            "Este tipo de documento no admite conversiones."
        )

    if target_type is None:
        target_type = allowed_targets[0]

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
        PurchaseLine.objects
        .select_for_update()
        .filter(document=source)
        .select_related("product", "document")
        .order_by("position", "id")
    )

    if not source_lines:
        raise ValidationError(
            "No se puede convertir un documento sin líneas."
        )

    reserved_quantities = _get_reserved_quantities(
        source_lines,
        target_type=target_type,
    )

    selected_lines = _normalise_conversion_lines(
        requested_lines=lines,
        source_lines=source_lines,
        reserved_quantities=reserved_quantities,
    )

    target = create_purchase_document(
        company=source.company,
        supplier=source.supplier,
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
        line = PurchaseLine(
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

    recalculate_purchase_document(target)

    return target
