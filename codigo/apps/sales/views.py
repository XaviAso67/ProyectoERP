
from datetime import date
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.forms import formset_factory
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.permissions import has_company_permission
from apps.catalog.models import Product
from apps.contacts.models import ContactPerson, PaymentTerm

from .forms import SalesDocumentForm, SalesLineForm
from .models import SalesDocument, SalesPaymentTermChange
from .services import (
    add_sales_line,
    create_sales_document,
    convert_sales_document,
    change_sales_document_payment_term,
    get_sales_line_pending_quantity,
    set_sales_document_status,
)


# ============================================================
# CONSTANTES
# ============================================================

CONVERSION_TARGETS = {
    "quote": ("order",),
    "order": ("delivery", "invoice"),
    "delivery": ("invoice",),
}

CONVERSION_SOURCE_STATUSES = {
    "quote": {"accepted", "confirmed"},
    "order": {"confirmed"},
    "delivery": {"delivered"},
}

CONVERSION_PERMISSIONS = {
    "order": "sales.confirm",
    "delivery": "sales.deliver",
    "invoice": "sales.invoice",
}

STATUS_TRANSITIONS = {
    "quote": {
        "draft": ["sent", "cancelled"],
        "sent": ["accepted", "confirmed", "rejected", "cancelled"],
        "accepted": ["cancelled"],
        "confirmed": ["cancelled"],
        "rejected": [],
    },
    "order": {
        "draft": ["sent", "confirmed", "cancelled"],
        "sent": ["confirmed", "cancelled"],
        "confirmed": ["cancelled"],
    },
    "delivery": {
        "draft": ["delivered", "cancelled"],
        "delivered": ["cancelled"],
    },
    "invoice": {
        "draft": ["issued", "cancelled"],
        "issued": ["cancelled"],
        "posted": [],
        "cancelled": [],
    },
}


# ============================================================
# COMPROBACIÓN CENTRAL DE PERMISOS
# ============================================================

def require_sales_permission(request, permission_code):
    """
    Exige un permiso en la empresa activa.
    """
    if not has_company_permission(request, permission_code):
        raise PermissionDenied(
            "No tienes permiso para realizar esta operación "
            "en la empresa activa."
        )


def get_status_permission(document, new_status):
    """
    Determina el permiso necesario según el nuevo estado.
    """

    if new_status == "cancelled":
        return "sales.cancel"

    if (
        document.document_type == "quote"
        and new_status == "rejected"
    ):
        return "sales.cancel"

    if new_status == "sent":
        return "sales.edit"

    if (
        document.document_type in ("quote", "order")
        and new_status in ("accepted", "confirmed")
    ):
        return "sales.confirm"

    if (
        document.document_type == "delivery"
        and new_status == "delivered"
    ):
        return "sales.deliver"

    if (
        document.document_type == "invoice"
        and new_status == "issued"
    ):
        return "sales.invoice"

    return None


# ============================================================
# HISTORIAL COMPLETO DE DOCUMENTOS DERIVADOS
# ============================================================

def get_all_derived_documents(document, company):
    """
    Obtiene todos los documentos descendientes de un documento,
    incluyendo los derivados indirectamente.
    """

    derived_documents = []
    pending_parent_ids = [document.pk]
    visited_ids = {document.pk}

    while pending_parent_ids:
        children = list(
            SalesDocument.objects
            .filter(
                company=company,
                source_document_id__in=pending_parent_ids,
            )
            .select_related(
                "customer",
                "source_document",
            )
            .order_by("-document_date", "-id")
        )

        next_parent_ids = []

        for child in children:
            if child.pk in visited_ids:
                continue

            visited_ids.add(child.pk)
            derived_documents.append(child)
            next_parent_ids.append(child.pk)

        pending_parent_ids = next_parent_ids

    derived_documents.sort(
        key=lambda item: (
            item.document_date,
            item.pk,
        ),
        reverse=True,
    )

    return derived_documents


# ============================================================
# LISTADO DE DOCUMENTOS
# ============================================================

@login_required
def index(request):
    company = getattr(request, "current_company", None)

    if company is None:
        return render(request, "core/no_company.html")

    require_sales_permission(request, "sales.view")

    documents = (
        SalesDocument.objects
        .filter(company=company)
        .select_related("customer")
        .order_by("-document_date", "-id")
    )

    search = request.GET.get("q", "").strip()
    selected_type = request.GET.get("type", "").strip()
    selected_status = request.GET.get("status", "").strip()

    valid_types = {
        value for value, label in SalesDocument.TYPES
    }

    valid_statuses = {
        value for value, label in SalesDocument.STATUSES
    }

    if selected_type not in valid_types:
        selected_type = ""

    if selected_status not in valid_statuses:
        selected_status = ""

    if selected_type:
        documents = documents.filter(
            document_type=selected_type
        )

    if selected_status:
        documents = documents.filter(
            status=selected_status
        )

    if search:
        documents = documents.filter(
            Q(number__icontains=search)
            | Q(customer__name__icontains=search)
            | Q(customer__legal_name__icontains=search)
            | Q(contact_name__icontains=search)
            | Q(contact_legal_name__icontains=search)
            | Q(external_reference__icontains=search)
        )

    paginator = Paginator(documents, 25)
    page_obj = paginator.get_page(request.GET.get("page"))

    pagination_query = urlencode({
        "q": search,
        "type": selected_type,
        "status": selected_status,
    })

    context = {
        "company": company,
        "page_obj": page_obj,
        "documents": page_obj.object_list,
        "search": search,
        "selected_type": selected_type,
        "selected_status": selected_status,
        "document_types": SalesDocument.TYPES,
        "document_statuses": SalesDocument.STATUSES,
        "pagination_query": pagination_query,
        "total_documents": paginator.count,
    }

    return render(
        request,
        "sales/sales_list.html",
        context,
    )


# ============================================================
# CREAR DOCUMENTOS
# ============================================================

@login_required
def create(request, document_type):
    company = getattr(request, "current_company", None)

    if company is None:
        return render(request, "core/no_company.html")

    valid_types = {
        value for value, label in SalesDocument.TYPES
    }

    if document_type not in valid_types:
        messages.error(
            request,
            "El tipo de documento no es válido.",
        )
        return redirect("sales:index")

    creation_permissions = {
        "quote": "sales.create",
        "order": "sales.create",
        "delivery": "sales.deliver",
        "invoice": "sales.invoice",
    }

    require_sales_permission(
        request,
        creation_permissions[document_type],
    )

    SalesLineFormSet = formset_factory(
        SalesLineForm,
        extra=1,
        can_delete=True,
    )

    document_form = SalesDocumentForm(
        request.POST or None,
        company=company,
        document_type=document_type,
    )

    line_formset = SalesLineFormSet(
        request.POST or None,
        form_kwargs={"company": company},
        prefix="lines",
    )

    for form in line_formset.forms:
        form.fields["description"].required = False

    line_formset.empty_form.fields["description"].required = False

    contact_people = list(
        ContactPerson.objects.filter(
            contact__company=company,
            contact__contact_type__in=("customer", "both"),
            contact__active=True,
            active=True,
        )
        .order_by("contact_id", "-is_primary", "name")
        .values(
            "id",
            "contact_id",
            "name",
            "position",
            "department",
            "email",
            "phone",
            "mobile",
        )
    )

    if request.method == "POST":
        if document_form.is_valid() and line_formset.is_valid():
            try:
                line_data = []

                for form in line_formset:
                    cleaned = form.cleaned_data

                    if not cleaned or cleaned.get("DELETE"):
                        continue

                    product = cleaned.get("product")
                    description = (
                        cleaned.get("description") or ""
                    ).strip()

                    if product is None and not description:
                        continue

                    line_data.append({
                        "product": product,
                        "description": description,
                        "product_sku": (
                            cleaned.get("product_sku") or ""
                        ),
                        "unit": cleaned.get("unit") or "ud",
                        "quantity": cleaned.get("quantity"),
                        "unit_price": cleaned.get("unit_price"),
                        "discount_percent": (
                            cleaned.get("discount_percent")
                        ),
                        "vat_rate": cleaned.get("vat_rate"),
                    })

                if not line_data:
                    raise ValidationError(
                        "Debes introducir al menos una línea "
                        "de producto o descripción."
                    )

                data = document_form.cleaned_data

                with transaction.atomic():
                    document = create_sales_document(
                        company=company,
                        customer=data["customer"],
                        document_type=document_type,
                        document_date=data["document_date"],
                        due_date=data.get("due_date"),
                        external_reference=(
                            data.get("external_reference") or ""
                        ),
                        notes=data.get("notes") or "",
                        contact_person=data.get("contact_person"),
                    )

                    for line in line_data:
                        add_sales_line(
                            document=document,
                            **line,
                        )

                messages.success(
                    request,
                    f"El documento {document.number} "
                    "se ha creado correctamente.",
                )

                return redirect(
                    "sales:detail",
                    document_id=document.pk,
                )

            except ValidationError as exc:
                for error in exc.messages:
                    messages.error(request, error)

    products = list(
        Product.objects
        .filter(
            company=company,
            active=True,
        )
        .order_by("name")
        .values(
            "id",
            "sku",
            "name",
            "unit",
            "sale_price",
            "discount_percent",
            "sale_vat_rate",
        )
    )

    context = {
        "company": company,
        "document_type": document_type,
        "document_type_label": dict(
            SalesDocument.TYPES
        )[document_type],
        "document_form": document_form,
        "line_formset": line_formset,
        "product_catalog_json": products,
        "contact_people": contact_people,
    }

    return render(
        request,
        "sales/sales_form.html",
        context,
    )


# ============================================================
# DETALLE DEL DOCUMENTO
# ============================================================

@login_required
def detail(request, document_id):
    company = getattr(request, "current_company", None)

    if company is None:
        return render(request, "core/no_company.html")

    require_sales_permission(request, "sales.view")

    document = (
        SalesDocument.objects
        .filter(
            pk=document_id,
            company=company,
        )
        .select_related(
            "customer",
            "source_document",
            "contact_person",
            "payment_term",
        )
        .prefetch_related(
            "lines",
            "derived_documents",
            "payment_term_changes",
            "due_dates",
        )
        .first()
    )

    if document is None:
        messages.error(
            request,
            "El documento no existe en la empresa activa.",
        )
        return redirect("sales:index")

    lines = list(
        document.lines
        .select_related("product", "source_line")
        .order_by("position", "id")
    )

    for line in lines:
        if document.document_type == "invoice":
            line.pending_quantity = Decimal("0.000")
        else:
            line.pending_quantity = (
                get_sales_line_pending_quantity(line)
            )

    # --------------------------------------------------------
    # VENCIMIENTOS DE FACTURAS DE VENTA
    # --------------------------------------------------------

    due_dates = []
    due_dates_total = Decimal("0.00")
    due_dates_paid_total = Decimal("0.00")
    due_dates_pending_total = Decimal("0.00")

    due_dates_count = 0
    due_dates_pending_count = 0
    due_dates_partial_count = 0
    due_dates_paid_count = 0

    if document.document_type == "invoice":
        due_dates = list(
            document.due_dates.all().order_by(
                "installment_number",
                "due_date",
                "id",
            )
        )

        for due_date in due_dates:
            amount = due_date.amount or Decimal("0.00")
            amount_paid = (
                due_date.amount_paid or Decimal("0.00")
            )
            pending_amount = amount - amount_paid

            due_dates_total += amount
            due_dates_paid_total += amount_paid
            due_dates_pending_total += pending_amount

            if amount_paid <= 0:
                due_dates_pending_count += 1
            elif amount_paid >= amount:
                due_dates_paid_count += 1
            else:
                due_dates_partial_count += 1

        due_dates_count = len(due_dates)

    # --------------------------------------------------------
    # ESTADOS PERMITIDOS
    # --------------------------------------------------------

    possible_statuses = STATUS_TRANSITIONS.get(
        document.document_type,
        {},
    ).get(document.status, [])

    allowed_statuses = []

    for status in possible_statuses:
        permission_code = get_status_permission(
            document,
            status,
        )

        if (
            permission_code
            and has_company_permission(
                request,
                permission_code,
            )
        ):
            allowed_statuses.append(status)

    # --------------------------------------------------------
    # OPCIONES DE CONVERSIÓN
    # --------------------------------------------------------

    conversion_options = []

    allowed_targets = CONVERSION_TARGETS.get(
        document.document_type,
        (),
    )

    allowed_source_statuses = CONVERSION_SOURCE_STATUSES.get(
        document.document_type,
        set(),
    )

    can_start_conversion = (
        document.document_type in CONVERSION_TARGETS
        and document.status in allowed_source_statuses
    )

    if can_start_conversion:
        target_labels = dict(SalesDocument.TYPES)

        for target_type in allowed_targets:
            permission_code = CONVERSION_PERMISSIONS.get(
                target_type
            )

            if not permission_code:
                continue

            if not has_company_permission(
                request,
                permission_code,
            ):
                continue

            option_lines = []

            for line in lines:
                pending_quantity = get_sales_line_pending_quantity(
                    line,
                    target_type=target_type,
                )

                if pending_quantity > 0:
                    option_lines.append({
                        "line": line,
                        "pending_quantity": pending_quantity,
                    })

            if option_lines:
                conversion_options.append({
                    "target_type": target_type,
                    "target_type_label": target_labels.get(
                        target_type,
                        target_type,
                    ),
                    "lines": option_lines,
                    "has_pending": True,
                })

    derived_documents = get_all_derived_documents(
        document=document,
        company=company,
    )

    # --------------------------------------------------------
    # CONDICIONES DE PAGO
    # --------------------------------------------------------

    can_change_payment_term = (
        document.document_type == "invoice"
        and document.status in ("draft", "issued")
        and has_company_permission(
            request,
            "sales.override_payment_terms",
        )
    )

    payment_terms = []

    if can_change_payment_term:
        payment_terms = PaymentTerm.objects.filter(
            company=company,
            active=True,
        ).order_by("name")

    payment_term_changes = (
        SalesPaymentTermChange.objects
        .filter(
            company=company,
            document=document,
        )
        .select_related(
            "changed_by",
            "previous_payment_term",
            "new_payment_term",
        )
        .order_by("-changed_at", "-id")
    )

    context = {
        "company": company,
        "document": document,
        "lines": lines,
        "allowed_statuses": allowed_statuses,
        "status_labels": dict(SalesDocument.STATUSES),
        "conversion_options": conversion_options,
        "can_convert": bool(conversion_options),
        "can_post_invoice": has_company_permission(
            request,
            "accounting.post",
        ),
        "derived_documents": derived_documents,

        # Resumen de vencimientos.
        "due_dates": due_dates,
        "due_dates_total": due_dates_total,
        "due_dates_paid_total": due_dates_paid_total,
        "due_dates_pending_total": due_dates_pending_total,
        "due_dates_count": due_dates_count,
        "due_dates_pending_count": due_dates_pending_count,
        "due_dates_partial_count": due_dates_partial_count,
        "due_dates_paid_count": due_dates_paid_count,

        # Condiciones de pago y auditoría.
        "can_change_payment_term": can_change_payment_term,
        "payment_terms": payment_terms,
        "payment_term_changes": payment_term_changes,
    }

    return render(
        request,
        "sales/sales_detail.html",
        context,
    )


# ============================================================
# CAMBIAR CONDICIÓN DE PAGO DE UNA FACTURA
# ============================================================

@login_required
@require_POST
def change_payment_term(request, document_id):
    company = getattr(request, "current_company", None)

    if company is None:
        return render(request, "core/no_company.html")

    require_sales_permission(
        request,
        "sales.override_payment_terms",
    )

    document = SalesDocument.objects.filter(
        pk=document_id,
        company=company,
    ).first()

    if document is None:
        messages.error(
            request,
            "La factura no existe en la empresa activa.",
        )
        return redirect("sales:index")

    payment_term_id = request.POST.get(
        "payment_term",
        "",
    ).strip()

    reason = request.POST.get(
        "reason",
        "",
    ).strip()

    try:
        if not payment_term_id:
            raise ValidationError(
                "Debes seleccionar una condición de pago."
            )

        payment_term = PaymentTerm.objects.filter(
            pk=payment_term_id,
            company=company,
            active=True,
        ).first()

        if payment_term is None:
            raise ValidationError(
                "La condición seleccionada no existe, "
                "está inactiva o pertenece a otra empresa."
            )

        updated_document = change_sales_document_payment_term(
            document=document,
            payment_term=payment_term,
            reason=reason,
            request=request,
        )

        messages.success(
            request,
            f"La condición de pago de "
            f"{updated_document.number} se ha cambiado correctamente. "
            "El cambio ha quedado registrado en la auditoría.",
        )

    except ValidationError as exc:
        for error in exc.messages:
            messages.error(request, error)

    return redirect(
        "sales:detail",
        document_id=document_id,
    )


# ============================================================
# CAMBIAR ESTADO
# ============================================================

@login_required
@require_POST
def change_status(request, document_id):
    company = getattr(request, "current_company", None)

    if company is None:
        return render(request, "core/no_company.html")

    document = SalesDocument.objects.filter(
        pk=document_id,
        company=company,
    ).first()

    if document is None:
        messages.error(
            request,
            "El documento no existe en la empresa activa.",
        )
        return redirect("sales:index")

    new_status = request.POST.get("status", "").strip()

    valid_transitions = STATUS_TRANSITIONS.get(
        document.document_type,
        {},
    ).get(document.status, [])

    if new_status not in valid_transitions:
        messages.error(
            request,
            "La transición solicitada no está permitida "
            "para el estado actual del documento.",
        )
        return redirect(
            "sales:detail",
            document_id=document_id,
        )

    required_permission = get_status_permission(
        document,
        new_status,
    )

    if not required_permission:
        raise PermissionDenied(
            "La transición solicitada no tiene un permiso "
            "configurado."
        )

    require_sales_permission(
        request,
        required_permission,
    )

    try:
        updated_document = set_sales_document_status(
            document,
            new_status,
        )

        messages.success(
            request,
            f"El estado del documento "
            f"{updated_document.number} se ha actualizado.",
        )

    except ValidationError as exc:
        for error in exc.messages:
            messages.error(request, error)

    return redirect(
        "sales:detail",
        document_id=document_id,
    )


# ============================================================
# CONVERTIR DOCUMENTOS
# ============================================================

@login_required
@require_POST
def convert(request, document_id):
    company = getattr(request, "current_company", None)

    if company is None:
        return render(request, "core/no_company.html")

    document = SalesDocument.objects.filter(
        pk=document_id,
        company=company,
    ).first()

    if document is None:
        messages.error(
            request,
            "El documento no existe en la empresa activa.",
        )
        return redirect("sales:index")

    try:
        target_type = request.POST.get(
            "target_type",
            "",
        ).strip()

        allowed_targets = CONVERSION_TARGETS.get(
            document.document_type,
            (),
        )

        allowed_source_statuses = CONVERSION_SOURCE_STATUSES.get(
            document.document_type,
            set(),
        )

        if target_type not in allowed_targets:
            raise ValidationError(
                "El tipo de documento de destino no es válido "
                "para este documento."
            )

        if document.status not in allowed_source_statuses:
            raise ValidationError(
                "El estado actual del documento no permite "
                "realizar esta conversión."
            )

        required_permission = CONVERSION_PERMISSIONS.get(
            target_type
        )

        if not required_permission:
            raise PermissionDenied(
                "La conversión solicitada no tiene un permiso "
                "configurado."
            )

        require_sales_permission(
            request,
            required_permission,
        )

        raw_date = request.POST.get(
            "document_date",
            "",
        ).strip()

        if raw_date:
            conversion_date = date.fromisoformat(raw_date)
        else:
            conversion_date = document.document_date

        requested_lines = []

        for line in document.lines.all():
            raw_quantity = request.POST.get(
                f"quantity_{line.pk}",
                "",
            ).strip()

            if not raw_quantity:
                continue

            try:
                quantity = Decimal(
                    raw_quantity.replace(",", ".")
                )
            except InvalidOperation:
                raise ValidationError(
                    f"La cantidad indicada para "
                    f"'{line.description}' no es válida."
                )

            if not quantity.is_finite():
                raise ValidationError(
                    f"La cantidad indicada para "
                    f"'{line.description}' no es válida."
                )

            if quantity <= 0:
                continue

            requested_lines.append({
                "source_line": line.pk,
                "quantity": quantity,
            })

        if not requested_lines:
            raise ValidationError(
                "Debes indicar una cantidad mayor que cero "
                "en al menos una línea."
            )

        new_document = convert_sales_document(
            source_document=document,
            target_type=target_type,
            document_date=conversion_date,
            lines=requested_lines,
        )

        messages.success(
            request,
            f"Se ha creado {new_document.number} "
            f"({new_document.get_document_type_display()}) "
            f"a partir de {document.number}.",
        )

        return redirect(
            "sales:detail",
            document_id=new_document.pk,
        )

    except (ValidationError, ValueError) as exc:
        if isinstance(exc, ValidationError):
            errors = exc.messages
        else:
            errors = [
                "La fecha o cantidad de conversión no es válida."
            ]

        for error in errors:
            messages.error(request, error)

    return redirect(
        "sales:detail",
        document_id=document_id,
    )
