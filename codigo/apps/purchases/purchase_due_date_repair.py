
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction

from apps.purchases.models import PurchaseDocument, PurchaseDueDate


def repair_posted_purchase_invoice_due_dates(dry_run=True):
    """
    Regulariza los vencimientos históricos que faltan en facturas
    de compra contabilizadas.

    No modifica facturas ni asientos contables.

    dry_run=True:
        Simula la operación sin guardar cambios.

    dry_run=False:
        Crea los vencimientos que faltan.
    """

    company_id = 1

    repairs = {
        "FC-000001": date(2026, 12, 4),
        "FC-000002": date(2026, 12, 31),
    }

    results = []
    errors = []

    with transaction.atomic():

        for number, due_date in repairs.items():

            invoice = (
                PurchaseDocument.objects
                .select_for_update()
                .filter(
                    company_id=company_id,
                    number=number,
                    document_type="bill",
                    status="posted",
                )
                .first()
            )

            if invoice is None:
                errors.append(
                    f"{number}: no existe o no está contabilizada."
                )
                continue

            existing = PurchaseDueDate.objects.filter(
                invoice=invoice
            )

            if existing.exists():
                errors.append(
                    f"{number}: ya tiene vencimientos. "
                    "No se modifica."
                )
                continue

            amount = Decimal(invoice.total).quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP,
            )

            if amount <= 0:
                errors.append(
                    f"{number}: importe no válido."
                )
                continue

            results.append({
                "invoice": invoice,
                "number": number,
                "due_date": due_date,
                "amount": amount,
            })

        if errors:
            transaction.set_rollback(True)
            return {
                "dry_run": dry_run,
                "created": 0,
                "errors": errors,
                "details": [],
            }

        details = []

        for item in results:
            details.append({
                "factura": item["number"],
                "vencimiento": item["due_date"],
                "importe": item["amount"],
            })

        if not dry_run:

            PurchaseDueDate.objects.bulk_create([
                PurchaseDueDate(
                    company_id=company_id,
                    invoice=item["invoice"],
                    installment_number=1,
                    due_date=item["due_date"],
                    amount=item["amount"],
                    amount_paid=Decimal("0.00"),
                )
                for item in results
            ])

        return {
            "dry_run": dry_run,
            "created": 0 if dry_run else len(results),
            "errors": [],
            "details": details,
        }
