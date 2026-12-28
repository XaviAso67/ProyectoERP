
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db.models import Q
from django.utils import timezone

from apps.core.models import TimeStampedModel


# ============================================================
# RELACIONES ENTRE TIPOS DOCUMENTALES
# ============================================================

SOURCE_DOCUMENT_TYPES = {
    "order": {"quote"},
    "delivery": {"order"},
    "invoice": {"order", "delivery"},
}


class SalesDocument(TimeStampedModel):

    TYPES = [
        ("quote", "Presupuesto"),
        ("order", "Pedido"),
        ("delivery", "Albarán"),
        ("invoice", "Factura"),
    ]

    STATUSES = [
        ("draft", "Borrador"),
        ("sent", "Enviado"),
        ("confirmed", "Confirmado"),
        ("accepted", "Aceptado"),
        ("rejected", "Rechazado"),
        ("delivered", "Entregado"),
        ("issued", "Emitida"),
        ("posted", "Contabilizado"),
        ("cancelled", "Anulado"),
    ]

    company = models.ForeignKey(
        "accounts.Company",
        on_delete=models.PROTECT,
        related_name="sales_documents",
    )

    customer = models.ForeignKey(
        "contacts.Contact",
        on_delete=models.PROTECT,
        related_name="sales_documents",
    )

    contact_person = models.ForeignKey(
        "contacts.ContactPerson",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sales_documents",
        verbose_name="Interlocutor",
    )

    source_document = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="derived_documents",
    )

    document_type = models.CharField(
        max_length=20,
        choices=TYPES,
    )

    number = models.CharField(max_length=40)
    document_date = models.DateField()
    due_date = models.DateField(null=True, blank=True)

    # Condición de pago elegida para el documento.
    payment_term = models.ForeignKey(
        "contacts.PaymentTerm",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sales_documents",
        verbose_name="Condición de pago",
    )

    # Copia histórica del nombre de la condición.
    payment_term_name = models.CharField(
        max_length=120,
        blank=True,
    )

    external_reference = models.CharField(max_length=100, blank=True)

    # Copia histórica de los datos del cliente.
    contact_name = models.CharField(max_length=200, blank=True)
    contact_legal_name = models.CharField(max_length=220, blank=True)
    contact_tax_id = models.CharField(max_length=40, blank=True)
    contact_address = models.CharField(max_length=255, blank=True)
    contact_postal_code = models.CharField(max_length=15, blank=True)
    contact_city = models.CharField(max_length=100, blank=True)
    contact_province = models.CharField(max_length=100, blank=True)
    contact_country = models.CharField(max_length=2, blank=True)
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=40, blank=True)

    # Copia histórica del interlocutor.
    contact_person_name = models.CharField(max_length=150, blank=True)
    contact_person_position = models.CharField(max_length=120, blank=True)
    contact_person_department = models.CharField(max_length=120, blank=True)
    contact_person_email = models.EmailField(blank=True)
    contact_person_phone = models.CharField(max_length=40, blank=True)
    contact_person_mobile = models.CharField(max_length=40, blank=True)

    payment_method = models.CharField(max_length=20, blank=True)
    payment_term_days = models.PositiveSmallIntegerField(default=0)

    # Importes del documento.
    net_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
    )

    discount_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
    )

    tax_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
    )

    total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
    )

    status = models.CharField(
        max_length=20,
        choices=STATUSES,
        default="draft",
    )

    notes = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "document_type", "number"],
                name="uq_sales_doc_number",
            )
        ]
        ordering = ["-document_date", "-id"]
        verbose_name = "Documento de venta"
        verbose_name_plural = "Documentos de venta"

    def clean(self):
        super().clean()

        errors = {}

        if self.company_id and self.customer_id:
            from apps.contacts.models import Contact

            customer_valid = Contact.objects.filter(
                pk=self.customer_id,
                company_id=self.company_id,
                contact_type__in=[
                    Contact.CUSTOMER,
                    Contact.BOTH,
                ],
            ).exists()

            if not customer_valid:
                errors["customer"] = (
                    "El cliente debe pertenecer a la empresa del documento "
                    "y estar clasificado como cliente."
                )

        if self.contact_person_id and self.customer_id:
            from apps.contacts.models import ContactPerson

            person_valid = ContactPerson.objects.filter(
                pk=self.contact_person_id,
                contact_id=self.customer_id,
            ).exists()

            if not person_valid:
                errors["contact_person"] = (
                    "El interlocutor debe pertenecer al cliente "
                    "indicado en el documento."
                )

        elif self.contact_person_id and not self.customer_id:
            errors["contact_person"] = (
                "No se puede asignar un interlocutor sin indicar un cliente."
            )

        if self.payment_term_id and self.company_id:
            if self.payment_term.company_id != self.company_id:
                errors["payment_term"] = (
                    "La condición de pago debe pertenecer "
                    "a la misma empresa del documento."
                )

        allowed_source_types = SOURCE_DOCUMENT_TYPES.get(
            self.document_type,
            set(),
        )

        if self.source_document_id:
            source = self.source_document

            if (
                self.company_id
                and source.company_id != self.company_id
            ):
                errors["source_document"] = (
                    "El documento de origen debe pertenecer "
                    "a la misma empresa."
                )

            elif (
                self.customer_id
                and source.customer_id != self.customer_id
            ):
                errors["source_document"] = (
                    "El documento de origen debe corresponder "
                    "al mismo cliente."
                )

            elif source.document_type not in allowed_source_types:
                errors["source_document"] = (
                    "El tipo de documento de origen no es válido "
                    "para esta conversión."
                )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.number} - {self.get_document_type_display()}"


class SalesLine(TimeStampedModel):

    document = models.ForeignKey(
        SalesDocument,
        on_delete=models.PROTECT,
        related_name="lines",
    )

    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="sales_lines",
    )

    source_line = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="derived_lines",
        verbose_name="Línea de origen",
    )

    product_sku = models.CharField(max_length=60, blank=True)
    description = models.CharField(max_length=255)
    unit = models.CharField(max_length=20, default="ud")

    quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        default=1,
        validators=[MinValueValidator(Decimal("0"))],
    )

    unit_price = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=0,
    )

    discount_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        validators=[
            MinValueValidator(Decimal("0")),
            MaxValueValidator(Decimal("100")),
        ],
    )

    discount_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
    )

    vat_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=21,
        validators=[
            MinValueValidator(Decimal("0")),
            MaxValueValidator(Decimal("100")),
        ],
    )

    net_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
    )

    tax_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
    )

    line_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
    )

    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]
        verbose_name = "Línea de venta"
        verbose_name_plural = "Líneas de venta"

    def clean(self):
        super().clean()

        errors = {}

        if self.product_id and self.document_id:
            if self.product.company_id != self.document.company_id:
                errors["product"] = (
                    "El producto no pertenece a la empresa del documento."
                )

        if self.source_line_id and self.document_id:
            if not self.document.source_document_id:
                errors["source_line"] = (
                    "No se puede indicar una línea de origen "
                    "si el documento no tiene documento de origen."
                )

            elif (
                self.source_line.document_id
                != self.document.source_document_id
            ):
                errors["source_line"] = (
                    "La línea de origen no pertenece al documento "
                    "del que procede esta conversión."
                )

            elif (
                self.source_line.document.company_id
                != self.document.company_id
            ):
                errors["source_line"] = (
                    "La línea de origen pertenece a otra empresa."
                )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.description


class SalesDueDate(TimeStampedModel):
    """
    Vencimiento individual de una factura de venta.

    Los importes se preparan antes de contabilizar la factura.
    Después de contabilizarla, se permite actualizar el importe
    cobrado, pero no alterar el calendario original.
    """

    company = models.ForeignKey(
        "accounts.Company",
        on_delete=models.PROTECT,
        related_name="sales_due_dates",
    )

    invoice = models.ForeignKey(
        SalesDocument,
        on_delete=models.PROTECT,
        related_name="due_dates",
        limit_choices_to={"document_type": "invoice"},
    )

    installment_number = models.PositiveSmallIntegerField(
        verbose_name="Número de vencimiento",
    )

    due_date = models.DateField(
        verbose_name="Fecha de vencimiento",
    )

    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
        verbose_name="Importe",
    )

    amount_paid = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
        verbose_name="Importe cobrado",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["invoice", "installment_number"],
                name="uq_sales_due_installment",
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="ck_sales_due_amount_positive",
            ),
            models.CheckConstraint(
                condition=Q(amount_paid__gte=0),
                name="ck_sales_due_paid_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(amount_paid__lte=models.F("amount")),
                name="ck_sales_due_paid_lte_amount",
            ),
        ]
        ordering = ["due_date", "installment_number"]
        verbose_name = "Vencimiento de venta"
        verbose_name_plural = "Vencimientos de venta"

    @property
    def pending_amount(self):
        return self.amount - self.amount_paid

    @property
    def status(self):
        if self.amount_paid >= self.amount:
            return "paid"

        if self.due_date < timezone.localdate():
            return "overdue"

        if self.amount_paid > 0:
            return "partial"

        return "pending"

    @property
    def status_display(self):
        return {
            "pending": "Pendiente",
            "partial": "Parcialmente cobrado",
            "paid": "Cobrado",
            "overdue": "Vencido",
        }.get(self.status, self.status)

    def clean(self):
        super().clean()

        errors = {}

        if self.invoice_id:
            invoice_data = (
                SalesDocument.objects
                .filter(pk=self.invoice_id)
                .values(
                    "document_type",
                    "company_id",
                    "status",
                )
                .first()
            )

            if invoice_data is None:
                errors["invoice"] = (
                    "La factura indicada no existe."
                )

            else:
                if invoice_data["document_type"] != "invoice":
                    errors["invoice"] = (
                        "Los vencimientos solo pueden pertenecer "
                        "a facturas de venta."
                    )

                if (
                    self.company_id
                    and invoice_data["company_id"] != self.company_id
                ):
                    errors["company"] = (
                        "La empresa debe coincidir con la empresa de la factura."
                    )

                invoice_status = invoice_data["status"]

                if invoice_status == "posted":
                    previous = None

                    if self.pk:
                        previous = type(self).objects.filter(
                            pk=self.pk
                        ).values(
                            "company_id",
                            "invoice_id",
                            "installment_number",
                            "due_date",
                            "amount",
                        ).first()

                    if previous is None:
                        errors["invoice"] = (
                            "No se pueden añadir vencimientos "
                            "a una factura contabilizada."
                        )

                    elif (
                        previous["company_id"] != self.company_id
                        or previous["invoice_id"] != self.invoice_id
                        or previous["installment_number"] != self.installment_number
                        or previous["due_date"] != self.due_date
                        or previous["amount"] != self.amount
                    ):
                        errors["invoice"] = (
                            "No se pueden modificar la fecha ni el importe "
                            "de un vencimiento contabilizado."
                        )

                if invoice_status == "cancelled":
                    errors["invoice"] = (
                        "No se pueden crear vencimientos para una factura anulada."
                    )

        if self.amount_paid > self.amount:
            errors["amount_paid"] = (
                "El importe cobrado no puede superar el importe "
                "del vencimiento."
            )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        invoice_status = (
            SalesDocument.objects
            .filter(pk=self.invoice_id)
            .values_list("status", flat=True)
            .first()
        )

        if invoice_status == "posted":
            raise ValidationError(
                "No se pueden eliminar vencimientos "
                "de una factura contabilizada."
            )

        return super().delete(*args, **kwargs)

    def __str__(self):
        return (
            f"{self.invoice.number} - "
            f"Vencimiento {self.installment_number}"
        )


class SalesPaymentTermChange(TimeStampedModel):
    """
    Registro de auditoría de cambios excepcionales de condiciones
    de pago en documentos de venta.

    Se conservan los nombres anteriores y nuevos aunque las
    condiciones de pago se modifiquen o eliminen posteriormente.
    """

    company = models.ForeignKey(
        "accounts.Company",
        on_delete=models.PROTECT,
        related_name="sales_payment_term_changes",
        verbose_name="Empresa",
    )

    document = models.ForeignKey(
        SalesDocument,
        on_delete=models.PROTECT,
        related_name="payment_term_changes",
        verbose_name="Documento",
    )

    previous_payment_term = models.ForeignKey(
        "contacts.PaymentTerm",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sales_previous_term_changes",
        verbose_name="Condición anterior",
    )

    new_payment_term = models.ForeignKey(
        "contacts.PaymentTerm",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sales_new_term_changes",
        verbose_name="Condición nueva",
    )

    previous_payment_term_name = models.CharField(
        max_length=120,
        blank=True,
        verbose_name="Nombre anterior",
    )

    new_payment_term_name = models.CharField(
        max_length=120,
        blank=True,
        verbose_name="Nombre nuevo",
    )

    reason = models.TextField(
        verbose_name="Motivo del cambio",
    )

    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="sales_payment_term_changes",
        verbose_name="Usuario que realizó el cambio",
    )

    changed_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Fecha y hora del cambio",
    )

    class Meta:
        ordering = ["-changed_at", "-id"]
        verbose_name = "Cambio de condición de pago"
        verbose_name_plural = "Cambios de condiciones de pago"

    def clean(self):
        super().clean()

        errors = {}

        if (
            self.document_id
            and self.company_id
            and self.document.company_id != self.company_id
        ):
            errors["company"] = (
                "La empresa debe coincidir con la del documento."
            )

        for field_name in (
            "previous_payment_term",
            "new_payment_term",
        ):
            term_id = getattr(self, f"{field_name}_id")

            if term_id and self.company_id:
                term = getattr(self, field_name)

                if term.company_id != self.company_id:
                    errors[field_name] = (
                        "La condición de pago debe pertenecer "
                        "a la empresa del documento."
                    )

        if not self.reason or not self.reason.strip():
            errors["reason"] = (
                "Debes indicar el motivo del cambio."
            )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return (
            f"{self.document.number} - "
            f"Cambio de condición de pago"
        )
