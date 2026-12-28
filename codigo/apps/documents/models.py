
from django.db import models

from apps.core.models import TimeStampedModel


class DocumentTemplate(TimeStampedModel):

    TYPES = [
        ("", "Plantilla general de empresa"),
        ("sales_quote", "Presupuesto de venta"),
        ("sales_order", "Pedido de venta"),
        ("sales_delivery", "Albarán de venta"),
        ("sales_invoice", "Factura de venta"),
        ("purchase_quote", "Presupuesto de compra"),
        ("purchase_order", "Pedido de compra"),
        ("purchase_receipt", "Recepción de compra"),
        ("purchase_bill", "Factura de compra"),
    ]

    company = models.ForeignKey(
        "accounts.Company",
        on_delete=models.PROTECT,
        related_name="document_templates"
    )

    name = models.CharField(max_length=120)

    description = models.TextField(blank=True)

    document_type = models.CharField(
        max_length=30,
        choices=TYPES,
        blank=True,
        default=""
    )

    is_default = models.BooleanField(default=False)

    configuration = models.JSONField(
        default=dict,
        blank=True
    )

    footer_text = models.TextField(blank=True)

    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["document_type", "name"]
        verbose_name = "Plantilla de documento"
        verbose_name_plural = "Plantillas de documentos"

    def __str__(self):
        document_type = (
            self.get_document_type_display()
            if self.document_type
            else "Plantilla general"
        )

        return f"{self.name} - {document_type}"
