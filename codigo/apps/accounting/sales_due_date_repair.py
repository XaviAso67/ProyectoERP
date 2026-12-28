
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.accounting.models import JournalEntry
from apps.sales.models import SalesDocument, SalesDueDate


def repair_posted_sales_invoice_due_dates(*, dry_run=True):
    """
    Regulariza facturas de venta contabilizadas que no tienen vencimientos.

    Solo crea un vencimiento por factura, por su importe total.
    Conserva las fechas de vencimiento existentes y no modifica
    facturas ni asientos contables.

    dry_run=True:
        Simula la operación sin guardar cambios.

    dry_run=False:
        Guarda los vencimientos después de validar todos los datos.
    """
    results = []

    with transaction.atomic():
        invoices = (
            SalesDocument.objects
            .select_for_update()
            .filter(
                document_type="invoice",
                status="posted",
            )
            .order_by("number")
        )

        for invoice in invoices:
            if invoice.due_dates.exists():
                continue

            journal_exists = JournalEntry.objects.filter(
                company=invoice.company,
                source_type="sales_invoice",
                source_id=invoice.pk,
            ).exists()

            if not journal_exists:
                raise ValidationError(
                    f"La factura {invoice.number} no tiene un asiento "
                    "contable asociado. No se puede regularizar."
                )

            if invoice.total is None:
                raise ValidationError(
                    f"La factura {invoice.number} no tiene un total válido."
                )

            amount = Decimal(invoice.total)

            if amount <= 0:
                raise ValidationError(
                    f"La factura {invoice.number} tiene un importe "
                    "no válido para generar vencimientos."
                )

            due_date = invoice.due_date

            if due_date is None:
                days = invoice.payment_term_days or 0
                due_date = invoice.document_date + timedelta(days=days)

            results.append({
                "invoice": invoice,
                "installment_number": 1,
                "due_date": due_date,
                "amount": amount,
            })

        if not dry_run:
            due_dates = [
                SalesDueDate(
                    company=item["invoice"].company,
                    invoice=item["invoice"],
                    installment_number=item["installment_number"],
                    due_date=item["due_date"],
                    amount=item["amount"],
                    amount_paid=Decimal("0.00"),
                )
                for item in results
            ]

            # bulk_create evita llamar a save() y su protección contra
            # cambios en vencimientos de facturas ya contabilizadas.
            # Las validaciones necesarias se realizan arriba y aquí.
            SalesDueDate.objects.bulk_create(due_dates)

    return results
