
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from apps.accounting.purchases_services import post_purchase_bill

from .models import PurchaseDocument


@login_required
@require_POST
def post_bill(request, document_id):
    company = getattr(request, "current_company", None)

    if company is None:
        return render(request, "core/no_company.html")

    document = PurchaseDocument.objects.filter(
        pk=document_id,
        company=company,
    ).first()

    if document is None:
        messages.error(
            request,
            "La factura de compra no existe en la empresa activa.",
        )
        return redirect("purchases:index")

    try:
        entry = post_purchase_bill(
            company=company,
            bill=document,
        )

        messages.success(
            request,
            (
                f"La factura de compra {document.number} "
                f"se ha contabilizado correctamente. "
                f"Asiento contable: {entry.number}."
            ),
        )

    except ValidationError as exc:
        for error in exc.messages:
            messages.error(request, error)

    return redirect(
        "purchases:detail",
        document_id=document.pk,
    )
