
from decimal import Decimal
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q, Sum
from django.forms import formset_factory
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.contacts.models import ContactPerson

from .forms import (
    PurchaseConversionForm,
    PurchaseConversionLineForm,
    PurchaseDocumentForm,
    PurchaseLineForm,
)
from .models import PurchaseDocument, PurchaseLine
from .services import (
    DOCUMENT_CONVERSIONS,
    RESERVATION_STATUSES,
    add_purchase_line,
    convert_purchase_document,
    create_purchase_document,
    set_purchase_document_status,
)


@login_required
def index(request):
    company = getattr(request, "current_company", None)

    if company is None:
        return render(request, "core/no_company.html")

    documents = (
        PurchaseDocument.objects
        .filter(company=company)
        .select_related("supplier")
        .order_by("-document_date", "-id")
    )

    search = request.GET.get("q", "").strip()
    selected_type = request.GET.get("type", "").strip()
    selected_status = request.GET.get("status", "").strip()

    valid_types = {value for value, label in PurchaseDocument.TYPES}
    valid_statuses = {
        value for value, label in PurchaseDocument.STATUSES
    }

    if selected_type not in valid_types:
        selected_type = ""

    if selected_status not in valid_statuses:
        selected_status = ""

    if selected_type:
        documents = documents.filter(document_type=selected_type)

    if selected_status:
        documents = documents.filter(status=selected_status)

    if search:
        documents = documents.filter(
            Q(number__icontains=search)
            | Q(supplier__name__icontains=search)
            | Q(supplier__legal_name__icontains=search)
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
        "document_types": PurchaseDocument.TYPES,
        "document_statuses": PurchaseDocument.STATUSES,
        "pagination_query": pagination_query,
        "total_documents": paginator.count,
    }

    return render(request, "purchases/purchase_list.html", context)


@login_required
def create(request, document_type):
    company = getattr(request, "current_company", None)

    if company is None:
        return render(request, "core/no_company.html")

    valid_types = {
        value for value, label in PurchaseDocument.TYPES
    }

    if document_type not in valid_types:
        messages.error(request, "El tipo de documento no es válido.")
        return redirect("purchases:index")

    PurchaseLineFormSet = formset_factory(
        PurchaseLineForm,
        extra=1,
        can_delete=True,
    )

    document_form = PurchaseDocumentForm(
        request.POST or None,
        company=company,
        document_type=document_type,
    )

    line_formset = PurchaseLineFormSet(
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
            contact__contact_type__in=("supplier", "both"),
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
                        "product_sku": cleaned.get("product_sku") or "",
                        "unit": cleaned.get("unit") or "ud",
                        "quantity": cleaned.get("quantity"),
                        "unit_price": cleaned.get("unit_price"),
                        "discount_percent": cleaned.get("discount_percent"),
                        "vat_rate": cleaned.get("vat_rate"),
                    })

                if not line_data:
                    raise ValidationError(
                        "Debes introducir al menos una línea "
                        "de producto o descripción."
                    )

                data = document_form.cleaned_data

                with transaction.atomic():
                    document = create_purchase_document(
                        company=company,
                        supplier=data["supplier"],
                        document_type=document_type,
                        document_date=data["document_date"],
                        due_date=data.get("due_date"),
                        external_reference=(
                            data.get("external_reference") or ""
                        ),
                        notes=data.get("notes") or "",
                        contact_person=data.get("contact_person"),
                        payment_method=data.get("payment_method"),
                        payment_term_days=data.get("payment_term_days"),
                        payment_term=data.get("payment_term"),
                    )

                    for line in line_data:
                        add_purchase_line(
                            document=document,
                            **line,
                        )

                messages.success(
                    request,
                    f"El documento {document.number} "
                    "se ha creado correctamente.",
                )

                return redirect(
                    "purchases:detail",
                    document_id=document.pk,
                )

            except ValidationError as exc:
                for error in exc.messages:
                    messages.error(request, error)

    context = {
        "company": company,
        "document_type": document_type,
        "document_type_label": dict(PurchaseDocument.TYPES)[document_type],
        "document_form": document_form,
        "line_formset": line_formset,
        "contact_people": contact_people,
    }

    return render(
        request,
        "purchases/purchase_form.html",
        context,
    )


@login_required
def detail(request, document_id):
    company = getattr(request, "current_company", None)

    if company is None:
        return render(request, "core/no_company.html")

    document = get_object_or_404(
        PurchaseDocument.objects
        .filter(company=company)
        .select_related(
            "supplier",
            "source_document",
            "contact_person",
            "payment_term",
        ),
        pk=document_id,
    )

    lines = (
        document.lines
        .select_related(
            "product",
            "source_line",
            "source_line__document",
        )
        .order_by("position", "id")
    )

    derived_documents = (
        document.derived_documents
        .select_related("supplier")
        .order_by("document_date", "id")
    )

    # Resumen de vencimientos.
    # Solo se calcula para facturas de compra contabilizadas.
    due_dates = []
    due_dates_total = Decimal("0.00")
    due_dates_paid_total = Decimal("0.00")
    due_dates_pending_total = Decimal("0.00")

    due_dates_count = 0
    due_dates_pending_count = 0
    due_dates_partial_count = 0
    due_dates_paid_count = 0

    if (
        document.document_type == "bill"
        and document.status == "posted"
    ):
        due_dates = list(
            document.due_dates.all().order_by(
                "installment_number",
                "id",
            )
        )

        due_dates_count = len(due_dates)

        for due_date in due_dates:
            amount = due_date.amount or Decimal("0.00")
            amount_paid = (
                due_date.amount_paid or Decimal("0.00")
            )
            pending_amount = due_date.pending_amount

            due_dates_total += amount
            due_dates_paid_total += amount_paid
            due_dates_pending_total += pending_amount

            if amount_paid <= 0:
                due_dates_pending_count += 1
            elif pending_amount <= 0:
                due_dates_paid_count += 1
            else:
                due_dates_partial_count += 1

    context = {
        "company": company,
        "document": document,
        "lines": lines,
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
    }

    return render(
        request,
        "purchases/purchase_detail.html",
        context,
    )


@login_required
def convert(request, document_id, target_type):
    """
    Convierte un documento de compra en otro documento.

    Permite conversiones completas o parciales y varias conversiones
    sucesivas, respetando las cantidades que siguen pendientes.
    """

    company = getattr(request, "current_company", None)

    if company is None:
        return render(request, "core/no_company.html")

    document = get_object_or_404(
        PurchaseDocument.objects
        .filter(company=company)
        .select_related(
            "supplier",
            "contact_person",
            "payment_term",
        ),
        pk=document_id,
    )

    allowed_targets = DOCUMENT_CONVERSIONS.get(
        document.document_type,
        (),
    )

    if target_type not in allowed_targets:
        messages.error(
            request,
            "No se permite convertir este documento al tipo solicitado.",
        )
        return redirect(
            "purchases:detail",
            document_id=document.pk,
        )

    source_lines = list(
        document.lines
        .select_related("product")
        .order_by("position", "id")
    )

    if not source_lines:
        messages.error(
            request,
            "El documento no tiene líneas para convertir.",
        )
        return redirect(
            "purchases:detail",
            document_id=document.pk,
        )

    initial_lines = []

    for line in source_lines:
        converted_quantity = (
            PurchaseLine.objects
            .filter(
                source_line_id=line.pk,
                document__status__in=RESERVATION_STATUSES,
            )
            .aggregate(total=Sum("quantity"))
            .get("total")
            or Decimal("0")
        )

        pending_quantity = line.quantity - converted_quantity

        if pending_quantity > 0:
            initial_lines.append({
                "source_line": line.pk,
                "quantity": pending_quantity,
            })

    if not initial_lines:
        messages.error(
            request,
            "No quedan cantidades pendientes para convertir.",
        )
        return redirect(
            "purchases:detail",
            document_id=document.pk,
        )

    ConversionLineFormSet = formset_factory(
        PurchaseConversionLineForm,
        extra=0,
    )

    form_data = request.POST if request.method == "POST" else None

    conversion_form = PurchaseConversionForm(
        form_data,
        initial={
            "document_date": timezone.localdate(),
        },
    )

    line_formset = ConversionLineFormSet(
        form_data,
        initial=initial_lines if request.method == "GET" else None,
        form_kwargs={
            "source_lines": document.lines.all(),
        },
        prefix="lines",
    )

    source_lines_by_id = {
        line.pk: line for line in source_lines
    }

    pending_by_line_id = {
        item["source_line"]: item["quantity"]
        for item in initial_lines
    }

    conversion_rows = []

    for form in line_formset.forms:
        if request.method == "POST":
            raw_line_id = form.data.get(
                form.add_prefix("source_line")
            )

            try:
                line_id = int(raw_line_id)
            except (TypeError, ValueError):
                line_id = None
        else:
            line_id = form.initial.get("source_line")

        source_line = source_lines_by_id.get(line_id)

        if source_line is None:
            continue

        pending_quantity = pending_by_line_id.get(
            source_line.pk,
            Decimal("0"),
        )

        converted_quantity = (
            source_line.quantity - pending_quantity
        )

        conversion_rows.append({
            "form": form,
            "line": source_line,
            "original_quantity": source_line.quantity,
            "converted_quantity": converted_quantity,
            "pending_quantity": pending_quantity,
        })

    if request.method == "POST":
        if conversion_form.is_valid() and line_formset.is_valid():
            try:
                conversion_lines = []

                for form in line_formset:
                    cleaned = form.cleaned_data

                    if not cleaned:
                        continue

                    quantity = cleaned.get("quantity")

                    if quantity is None or quantity <= 0:
                        continue

                    conversion_lines.append({
                        "source_line": cleaned["source_line"],
                        "quantity": quantity,
                    })

                if not conversion_lines:
                    raise ValidationError(
                        "Debes indicar una cantidad mayor que cero "
                        "en al menos una línea."
                    )

                with transaction.atomic():
                    new_document = convert_purchase_document(
                        source_document=document,
                        target_type=target_type,
                        document_date=conversion_form.cleaned_data[
                            "document_date"
                        ],
                        lines=conversion_lines,
                    )

                messages.success(
                    request,
                    f"El documento {new_document.number} "
                    f"se ha creado correctamente desde "
                    f"{document.number}.",
                )

                return redirect(
                    "purchases:detail",
                    document_id=new_document.pk,
                )

            except ValidationError as exc:
                for error in exc.messages:
                    messages.error(request, error)

    context = {
        "company": company,
        "document": document,
        "target_type": target_type,
        "target_type_label": dict(PurchaseDocument.TYPES).get(
            target_type,
            target_type,
        ),
        "conversion_form": conversion_form,
        "line_formset": line_formset,
        "conversion_rows": conversion_rows,
    }

    return render(
        request,
        "purchases/purchase_convert.html",
        context,
    )


@login_required
@require_POST
def change_status(request, document_id, new_status):
    company = getattr(request, "current_company", None)

    if company is None:
        return render(request, "core/no_company.html")

    document = get_object_or_404(
        PurchaseDocument.objects.filter(company=company),
        pk=document_id,
    )

    try:
        with transaction.atomic():
            set_purchase_document_status(document, new_status)

        messages.success(
            request,
            f"El estado del documento {document.number} "
            "se ha actualizado correctamente.",
        )

    except ValidationError as exc:
        for error in exc.messages:
            messages.error(request, error)

    return redirect(
        "purchases:detail",
        document_id=document.pk,
    )
