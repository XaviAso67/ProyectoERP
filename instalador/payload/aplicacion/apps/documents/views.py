
import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.accounts.permissions import (
    has_company_permission,
    require_any_company_permission,
    require_company_permission,
)
from apps.sales.models import SalesDocument
from apps.purchases.models import PurchaseDocument

from .models import DocumentTemplate
from .pdf_engine import generate_document_pdf
from .template_services import (
    create_document_template,
    update_document_template,
    duplicate_document_template,
    set_default_document_template,
    set_document_template_active,
    delete_document_template,
)


def _get_company(request):
    company = getattr(request, "current_company", None)

    if company is None:
        raise Http404("No hay una empresa activa.")

    return company


def _get_company_document(request, model, document_id):
    """
    Obtiene un documento perteneciente exclusivamente
    a la empresa activa del usuario.
    """
    company = _get_company(request)

    return get_object_or_404(
        model.objects.select_related(
            "company",
            "source_document",
        ).prefetch_related("lines"),
        pk=document_id,
        company=company,
    )


def _get_company_template(request, template_id):
    """
    Obtiene una plantilla perteneciente exclusivamente
    a la empresa activa.
    """
    company = _get_company(request)

    return get_object_or_404(
        DocumentTemplate,
        pk=template_id,
        company=company,
    )


def _generate_pdf(request, document, module, inline=False):
    pdf = generate_document_pdf(
        document=document,
        module=module,
        template=None,
    )

    response = HttpResponse(
        pdf,
        content_type="application/pdf",
    )

    disposition = "inline" if inline else "attachment"

    response["Content-Disposition"] = (
        f'{disposition}; filename="{document.number}.pdf"'
    )

    return response


@login_required
def sales_document_print(request, document_id):
    document = _get_company_document(
        request,
        SalesDocument,
        document_id,
    )

    return _generate_pdf(
        request,
        document,
        "sales",
        inline=True,
    )


@login_required
def purchase_document_print(request, document_id):
    document = _get_company_document(
        request,
        PurchaseDocument,
        document_id,
    )

    return _generate_pdf(
        request,
        document,
        "purchases",
        inline=True,
    )


@login_required
def sales_document_pdf(request, document_id):
    document = _get_company_document(
        request,
        SalesDocument,
        document_id,
    )

    return _generate_pdf(
        request,
        document,
        "sales",
        inline=False,
    )


@login_required
def purchase_document_pdf(request, document_id):
    document = _get_company_document(
        request,
        PurchaseDocument,
        document_id,
    )

    return _generate_pdf(
        request,
        document,
        "purchases",
        inline=False,
    )


@login_required
@require_any_company_permission(
    "documents.templates.view",
    "documents.templates.edit",
)
def template_list(request):
    """
    Lista las plantillas de la empresa activa.
    """
    company = _get_company(request)

    templates = DocumentTemplate.objects.filter(
        company=company,
    ).order_by(
        "document_type",
        "-is_default",
        "name",
    )

    search = request.GET.get("q", "").strip()

    if search:
        templates = templates.filter(
            Q(name__icontains=search)
            | Q(description__icontains=search)
        )

    can_edit = has_company_permission(
        request,
        "documents.templates.edit",
    )

    context = {
        "company": company,
        "templates": templates,
        "search": search,
        "can_edit": can_edit,
    }

    return render(
        request,
        "documents/template_list.html",
        context,
    )


def _template_form_context(
    company,
    *,
    template=None,
    form_data=None,
    errors=None,
):
    """
    Prepara los datos comunes del formulario de plantillas.
    """
    if form_data is None:
        if template is not None:
            form_data = {
                "name": template.name,
                "description": template.description,
                "document_type": template.document_type,
                "footer_text": template.footer_text,
                "configuration": json.dumps(
                    template.configuration or {},
                    ensure_ascii=False,
                    indent=2,
                ),
            }
        else:
            form_data = {
                "name": "",
                "description": "",
                "document_type": "",
                "footer_text": "",
                "configuration": json.dumps(
                    {},
                    ensure_ascii=False,
                    indent=2,
                ),
            }

    return {
        "company": company,
        "template": template,
        "form_data": form_data,
        "document_types": DocumentTemplate.TYPES,
        "errors": errors or [],
        "is_edit": template is not None,
    }


def _read_template_form(request):
    """
    Lee y valida los datos básicos recibidos del formulario.
    """
    name = request.POST.get("name", "").strip()
    description = request.POST.get("description", "").strip()
    document_type = request.POST.get("document_type", "")
    footer_text = request.POST.get("footer_text", "")

    configuration_text = request.POST.get(
        "configuration",
        "{}",
    ).strip()

    if not configuration_text:
        configuration_text = "{}"

    try:
        configuration = json.loads(configuration_text)
    except json.JSONDecodeError as exc:
        raise ValidationError(
            f"La configuración JSON no es válida: {exc.msg}."
        )

    if not isinstance(configuration, dict):
        raise ValidationError(
            "La configuración debe ser un objeto JSON."
        )

    form_data = {
        "name": name,
        "description": description,
        "document_type": document_type,
        "footer_text": footer_text,
        "configuration": configuration_text,
    }

    return {
        "name": name,
        "description": description,
        "document_type": document_type,
        "footer_text": footer_text,
        "configuration": configuration,
        "form_data": form_data,
    }


def _validation_errors(exc):
    if hasattr(exc, "messages"):
        return exc.messages

    return [str(exc)]


@login_required
@require_company_permission("documents.templates.edit")
def template_create(request):
    """
    Crea una plantilla para la empresa activa.
    """
    company = _get_company(request)

    if request.method == "POST":
        try:
            data = _read_template_form(request)

            template = create_document_template(
                company,
                name=data["name"],
                description=data["description"],
                document_type=data["document_type"],
                configuration=data["configuration"],
                footer_text=data["footer_text"],
                active=request.POST.get("active") == "on",
                is_default=request.POST.get("is_default") == "on",
            )

            messages.success(
                request,
                f"La plantilla «{template.name}» se ha creado correctamente.",
            )

            return redirect("documents:template_list")

        except (ValidationError, ValueError) as exc:
            errors = _validation_errors(exc)

            context = _template_form_context(
                company,
                form_data=locals().get("data", {}).get(
                    "form_data",
                    request.POST,
                ),
                errors=errors,
            )

            return render(
                request,
                "documents/template_form.html",
                context,
                status=400,
            )

    context = _template_form_context(company)

    return render(
        request,
        "documents/template_form.html",
        context,
    )


@login_required
@require_company_permission("documents.templates.edit")
def template_edit(request, template_id):
    """
    Edita una plantilla de la empresa activa.
    """
    company = _get_company(request)

    template = _get_company_template(
        request,
        template_id,
    )

    if request.method == "POST":
        try:
            data = _read_template_form(request)

            template = update_document_template(
                company,
                template.pk,
                name=data["name"],
                description=data["description"],
                document_type=data["document_type"],
                configuration=data["configuration"],
                footer_text=data["footer_text"],
            )

            messages.success(
                request,
                f"La plantilla «{template.name}» se ha actualizado correctamente.",
            )

            return redirect("documents:template_list")

        except (ValidationError, ValueError) as exc:
            errors = _validation_errors(exc)

            context = _template_form_context(
                company,
                template=template,
                form_data=locals().get("data", {}).get(
                    "form_data",
                    request.POST,
                ),
                errors=errors,
            )

            return render(
                request,
                "documents/template_form.html",
                context,
                status=400,
            )

    context = _template_form_context(
        company,
        template=template,
    )

    return render(
        request,
        "documents/template_form.html",
        context,
    )


@login_required
@require_POST
@require_company_permission("documents.templates.edit")
def template_duplicate(request, template_id):
    """
    Duplica una plantilla de la empresa activa.
    """
    company = _get_company(request)

    try:
        template = duplicate_document_template(
            company,
            template_id,
            name=request.POST.get("name") or None,
        )

        messages.success(
            request,
            f"Se ha creado la copia «{template.name}».",
        )

    except ValidationError as exc:
        messages.error(
            request,
            " ".join(_validation_errors(exc)),
        )

    return redirect("documents:template_list")


@login_required
@require_POST
@require_company_permission("documents.templates.edit")
def template_set_default(request, template_id):
    """
    Establece una plantilla como predeterminada.
    """
    company = _get_company(request)

    try:
        template = set_default_document_template(
            company,
            template_id,
        )

        messages.success(
            request,
            f"«{template.name}» es ahora la plantilla predeterminada.",
        )

    except ValidationError as exc:
        messages.error(
            request,
            " ".join(_validation_errors(exc)),
        )

    return redirect("documents:template_list")


@login_required
@require_POST
@require_company_permission("documents.templates.edit")
def template_toggle_active(request, template_id):
    """
    Activa o desactiva una plantilla.
    """
    company = _get_company(request)

    try:
        template = _get_company_template(
            request,
            template_id,
        )

        new_active = not template.active

        template = set_document_template_active(
            company,
            template_id,
            new_active,
        )

        if template.active:
            messages.success(
                request,
                f"La plantilla «{template.name}» está activa.",
            )
        else:
            messages.success(
                request,
                f"La plantilla «{template.name}» se ha desactivado.",
            )

    except ValidationError as exc:
        messages.error(
            request,
            " ".join(_validation_errors(exc)),
        )

    return redirect("documents:template_list")


@login_required
@require_POST
@require_company_permission("documents.templates.edit")
def template_delete(request, template_id):
    """
    Elimina una plantilla de la empresa activa.
    """
    company = _get_company(request)

    try:
        template = _get_company_template(
            request,
            template_id,
        )

        template_name = template.name

        delete_document_template(
            company,
            template_id,
        )

        messages.success(
            request,
            f"La plantilla «{template_name}» se ha eliminado correctamente.",
        )

    except ValidationError as exc:
        messages.error(
            request,
            " ".join(_validation_errors(exc)),
        )

    return redirect("documents:template_list")
