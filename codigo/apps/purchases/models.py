
from django.db import models
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator

from apps.core.models import TimeStampedModel


# ============================================================
# RELACIONES ENTRE TIPOS DOCUMENTALES
# ============================================================

SOURCE_DOCUMENT_TYPES = {
    "order": ("quote",),
    "receipt": ("order",),
    "bill": ("order", "receipt"),
}


# ============================================================
# DOCUMENTOS DE COMPRA
# ============================================================

class PurchaseDocument(TimeStampedModel):

    TYPES = [
        ("quote", "Presupuesto de compra"),
        ("order", "Pedido de compra"),
        ("receipt", "Recepción de compra"),
        ("bill", "Factura de compra"),
    ]

    STATUSES = [
        ("draft", "Borrador"),
        ("sent", "Enviado"),
        ("confirmed", "Confirmado"),
        ("rejected", "Rechazado"),
        ("received", "Recibido"),
        ("posted", "Contabilizado"),
        ("cancelled", "Anulado"),
    ]

    company = models.ForeignKey(
        "accounts.Company",
        on_delete=models.PROTECT,
        related_name="purchase_documents",
    )

    supplier = models.ForeignKey(
        "contacts.Contact",
        on_delete=models.PROTECT,
        related_name="purchase_documents",
    )

    contact_person = models.ForeignKey(
        "contacts.ContactPerson",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="purchase_documents",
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

    external_reference = models.CharField(
        max_length=100,
        blank=True,
    )

    # Datos históricos del proveedor.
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

    # Condiciones comerciales e información histórica.
    payment_method = models.CharField(max_length=20, blank=True)
    payment_term_days = models.PositiveSmallIntegerField(default=0)

    payment_term = models.ForeignKey(
        "contacts.PaymentTerm",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="purchase_documents",
        verbose_name="Condición de pago",
    )

    payment_term_name = models.CharField(
        max_length=120,
        blank=True,
        verbose_name="Nombre histórico de la condición de pago",
    )

    # Importes.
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
                name="uq_purchase_doc_number",
            ),
        ]

        ordering = ["-document_date", "-id"]

        verbose_name = "Documento de compra"
        verbose_name_plural = "Documentos de compra"

    def clean(self):
        super().clean()

        errors = {}

        # ----------------------------------------------------
        # VALIDAR PROVEEDOR
        # ----------------------------------------------------

        if self.company_id and self.supplier_id:
            from apps.contacts.models import Contact

            supplier_valid = Contact.objects.filter(
                pk=self.supplier_id,
                company_id=self.company_id,
                contact_type__in=[
                    Contact.SUPPLIER,
                    Contact.BOTH,
                ],
            ).exists()

            if not supplier_valid:
                errors["supplier"] = (
                    "El proveedor debe pertenecer a la empresa "
                    "del documento y estar clasificado como proveedor."
                )

        # ----------------------------------------------------
        # VALIDAR INTERLOCUTOR
        # ----------------------------------------------------

        # No se comprueba active aquí: los documentos históricos
        # pueden conservar interlocutores que posteriormente se desactiven.
        if self.contact_person_id and self.supplier_id:
            from apps.contacts.models import ContactPerson

            person_valid = ContactPerson.objects.filter(
                pk=self.contact_person_id,
                contact_id=self.supplier_id,
            ).exists()

            if not person_valid:
                errors["contact_person"] = (
                    "El interlocutor debe pertenecer al proveedor "
                    "indicado en el documento."
                )

        elif self.contact_person_id and not self.supplier_id:
            errors["contact_person"] = (
                "No se puede asignar un interlocutor sin indicar un proveedor."
            )

        # ----------------------------------------------------
        # VALIDAR CONDICIÓN DE PAGO
        # ----------------------------------------------------

        if self.payment_term_id and self.company_id:
            if self.payment_term.company_id != self.company_id:
                errors["payment_term"] = (
                    "La condición de pago debe pertenecer "
                    "a la misma empresa que el documento."
                )

        # ----------------------------------------------------
        # VALIDAR DOCUMENTO DE ORIGEN
        # ----------------------------------------------------

        if self.source_document_id:

            source = self.source_document

            allowed_source_types = SOURCE_DOCUMENT_TYPES.get(
                self.document_type,
                (),
            )

            if not allowed_source_types:
                errors["source_document"] = (
                    "Este tipo de documento no admite "
                    "un documento de origen."
                )

            elif source.document_type not in allowed_source_types:
                errors["source_document"] = (
                    "El tipo de documento de origen no es válido "
                    "para esta conversión."
                )

            if source.company_id != self.company_id:
                errors["source_document"] = (
                    "El documento de origen debe pertenecer "
                    "a la misma empresa."
                )

            elif source.supplier_id != self.supplier_id:
                errors["source_document"] = (
                    "El documento de origen debe corresponder "
                    "al mismo proveedor."
                )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return (
            f"{self.number} - "
            f"{self.get_document_type_display()}"
        )


# ============================================================
# LÍNEAS DE DOCUMENTOS DE COMPRA
# ============================================================

class PurchaseLine(TimeStampedModel):

    document = models.ForeignKey(
        PurchaseDocument,
        on_delete=models.PROTECT,
        related_name="lines",
    )

    # Línea del documento anterior de la que procede.
    # Permite controlar conversiones parciales.
    source_line = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="derived_lines",
        verbose_name="Línea de origen",
    )

    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="purchase_lines",
    )

    # Datos históricos del producto.
    product_sku = models.CharField(max_length=60, blank=True)
    description = models.CharField(max_length=255)
    unit = models.CharField(max_length=20, default="ud")

    quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        default=1,
        validators=[MinValueValidator(0)],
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
            MinValueValidator(0),
            MaxValueValidator(100),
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

        verbose_name = "Línea de compra"
        verbose_name_plural = "Líneas de compra"

    def clean(self):
        super().clean()

        errors = {}

        # ----------------------------------------------------
        # VALIDAR PRODUCTO
        # ----------------------------------------------------

        if self.document_id and self.product_id:
            if self.product.company_id != self.document.company_id:
                errors["product"] = (
                    "El producto no pertenece a la empresa "
                    "del documento."
                )

        # ----------------------------------------------------
        # VALIDAR LÍNEA DE ORIGEN
        # ----------------------------------------------------

        if self.source_line_id:

            if not self.document_id:
                errors["source_line"] = (
                    "La línea debe pertenecer a un documento."
                )

            else:
                source_line = self.source_line
                document = self.document

                if not document.source_document_id:
                    errors["source_line"] = (
                        "El documento debe tener un documento "
                        "de origen para utilizar una línea de origen."
                    )

                elif (
                    source_line.document_id
                    != document.source_document_id
                ):
                    errors["source_line"] = (
                        "La línea de origen no pertenece "
                        "al documento de origen indicado."
                    )

                allowed_source_types = SOURCE_DOCUMENT_TYPES.get(
                    document.document_type,
                    (),
                )

                if (
                    source_line.document.document_type
                    not in allowed_source_types
                ):
                    errors["source_line"] = (
                        "El tipo de documento de la línea de origen "
                        "no es válido."
                    )

                if (
                    source_line.document.company_id
                    != document.company_id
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


# ============================================================
# VENCIMIENTOS DE FACTURAS DE COMPRA
# ============================================================

class PurchaseDueDate(TimeStampedModel):

    company = models.ForeignKey(
        "accounts.Company",
        on_delete=models.PROTECT,
        related_name="purchase_due_dates",
    )

    invoice = models.ForeignKey(
        PurchaseDocument,
        on_delete=models.PROTECT,
        related_name="due_dates",
        limit_choices_to={"document_type": "bill"},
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
        validators=[MinValueValidator(0.01)],
        verbose_name="Importe",
    )

    amount_paid = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
        verbose_name="Importe pagado",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["invoice", "installment_number"],
                name="uq_purchase_due_installment",
            ),
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="ck_purchase_due_amount_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(amount_paid__gte=0),
                name="ck_purchase_due_paid_nonnegative",
            ),
            models.CheckConstraint(
                condition=models.Q(amount_paid__lte=models.F("amount")),
                name="ck_purchase_due_paid_lte_amount",
            ),
        ]

        ordering = ["due_date", "installment_number"]

        verbose_name = "Vencimiento de compra"
        verbose_name_plural = "Vencimientos de compra"

    @property
    def pending_amount(self):
        return self.amount - self.amount_paid

    @property
    def status(self):
        if self.amount_paid <= 0:
            return "pending"

        if self.amount_paid >= self.amount:
            return "paid"

        return "partial"

    @property
    def status_display(self):
        return {
            "pending": "Pendiente",
            "partial": "Parcialmente pagado",
            "paid": "Pagado",
        }[self.status]

    def clean(self):
        super().clean()

        errors = {}

        if self.invoice_id:

            invoice = self.invoice

            if invoice.document_type != "bill":
                errors["invoice"] = (
                    "Los vencimientos solo pueden pertenecer "
                    "a facturas de compra."
                )

            if self.company_id and invoice.company_id != self.company_id:
                errors["company"] = (
                    "La empresa del vencimiento debe coincidir "
                    "con la empresa de la factura."
                )

            if invoice.status == "posted" and self.pk:
                try:
                    original = PurchaseDueDate.objects.get(pk=self.pk)

                    protected_fields = [
                        "company_id",
                        "invoice_id",
                        "installment_number",
                        "due_date",
                        "amount",
                    ]

                    for field in protected_fields:
                        if getattr(original, field) != getattr(self, field):
                            errors[field.replace("_id", "")] = (
                                "No se puede modificar este dato "
                                "en un vencimiento de una factura "
                                "contabilizada."
                            )

                except PurchaseDueDate.DoesNotExist:
                    pass

            elif invoice.status == "posted" and not self.pk:
                errors["invoice"] = (
                    "No se pueden añadir vencimientos a una "
                    "factura de compra contabilizada."
                )

        if self.amount_paid > self.amount:
            errors["amount_paid"] = (
                "El importe pagado no puede superar "
                "el importe del vencimiento."
            )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.invoice.status == "posted":
            raise ValidationError(
                "No se pueden eliminar vencimientos de una "
                "factura de compra contabilizada."
            )

        return super().delete(*args, **kwargs)

    def __str__(self):
        return (
            f"{self.invoice.number} - "
            f"Vencimiento {self.installment_number}"
        )
