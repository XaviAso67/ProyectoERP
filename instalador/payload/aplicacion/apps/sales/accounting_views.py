
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.permissions import has_company_permission
from apps.accounting.sales_services import post_sales_invoice

from .models import SalesDocument


@login_required
@require_POST
def post_invoice(request, document_id):
    company = getattr(request, "current_company", None)

    if company is None:
        return render(request, "core/no_company.html")

    if not has_company_permission(request, "accounting.post"):
        raise PermissionDenied(
            "No tienes permiso para contabilizar facturas "
            "en la empresa activa."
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

    try:
        entry = post_sales_invoice(
            company=company,
            invoice=document,
        )

        messages.success(
            request,
            (
                f"La factura {document.number} se ha "
                f"contabilizado correctamente. "
                f"Asiento contable: {entry.number}."
            ),
        )

    except ValidationError as exc:
        for error in exc.messages:
            messages.error(request, error)

    return redirect(
        "sales:detail",
        document_id=document.pk,
    )
