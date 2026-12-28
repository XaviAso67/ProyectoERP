
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel


class Contact(TimeStampedModel):
    # Relación comercial
    CUSTOMER = "customer"
    SUPPLIER = "supplier"
    BOTH = "both"

    TYPES = [
        (CUSTOMER, "Cliente"),
        (SUPPLIER, "Proveedor"),
        (BOTH, "Cliente y proveedor"),
    ]

    # Naturaleza del contacto
    PERSON = "person"
    COMPANY = "company"

    ENTITY_TYPES = [
        (PERSON, "Persona física"),
        (COMPANY, "Persona jurídica"),
    ]

    PAYMENT_METHODS = [
        ("transfer", "Transferencia bancaria"),
        ("direct_debit", "Domiciliación bancaria"),
        ("cash", "Efectivo"),
        ("card", "Tarjeta"),
        ("other", "Otro"),
    ]

    # Empresa propietaria
    company = models.ForeignKey(
        "accounts.Company",
        on_delete=models.PROTECT,
        related_name="contacts",
    )

    # Identificación
    code = models.CharField(max_length=40)

    contact_type = models.CharField(
        max_length=20,
        choices=TYPES,
    )

    entity_type = models.CharField(
        max_length=20,
        choices=ENTITY_TYPES,
        default=PERSON,
    )

    name = models.CharField(max_length=200)
    legal_name = models.CharField(max_length=220, blank=True)
    trade_name = models.CharField(max_length=200, blank=True)
    business_activity = models.CharField(max_length=200, blank=True)
    tax_id = models.CharField(max_length=40, blank=True)

    # Campo antiguo conservado para compatibilidad
    contact_person = models.CharField(max_length=150, blank=True)

    # Datos de contacto generales
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    mobile = models.CharField(max_length=40, blank=True)
    fax = models.CharField(max_length=40, blank=True)
    website = models.URLField(blank=True)

    # Dirección principal
    address = models.CharField(max_length=255, blank=True)
    postal_code = models.CharField(max_length=15, blank=True)
    city = models.CharField(max_length=100, blank=True)
    province = models.CharField(max_length=100, blank=True)
    country = models.CharField(max_length=2, default="ES")

    # Dirección de facturación
    billing_address = models.CharField(max_length=255, blank=True)
    billing_postal_code = models.CharField(max_length=15, blank=True)
    billing_city = models.CharField(max_length=100, blank=True)
    billing_province = models.CharField(max_length=100, blank=True)
    billing_country = models.CharField(max_length=2, blank=True)

    # Dirección de envío
    shipping_address = models.CharField(max_length=255, blank=True)
    shipping_postal_code = models.CharField(max_length=15, blank=True)
    shipping_city = models.CharField(max_length=100, blank=True)
    shipping_province = models.CharField(max_length=100, blank=True)
    shipping_country = models.CharField(max_length=2, blank=True)

    # Condiciones comerciales
    payment_method = models.CharField(
        max_length=20,
        choices=PAYMENT_METHODS,
        default="transfer",
    )

    payment_term_days = models.PositiveSmallIntegerField(default=0)

    payment_term = models.ForeignKey(
        "contacts.PaymentTerm",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="contacts",
        verbose_name="Condición de pago predeterminada",
    )

    credit_limit = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(Decimal("0"))],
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

    # Datos bancarios
    bank_name = models.CharField(max_length=120, blank=True)
    iban = models.CharField(max_length=34, blank=True)
    swift = models.CharField(max_length=11, blank=True)

    # Estado y observaciones
    active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "code"],
                name="uq_contact_company_code",
            )
        ]
        ordering = ["name"]
        verbose_name = "Contacto"
        verbose_name_plural = "Contactos"

    def clean(self):
        super().clean()

        if self.payment_term_id and self.company_id:
            if self.payment_term.company_id != self.company_id:
                raise ValidationError({
                    "payment_term": (
                        "La condición de pago debe pertenecer "
                        "a la misma empresa que el contacto."
                    )
                })

    def __str__(self):
        return f"{self.code} - {self.name}"


class PaymentTerm(TimeStampedModel):
    """
    Condición de pago reutilizable por empresa.

    Ejemplos:
    - Contado.
    - 30 días fecha factura.
    - 30 días fin de mes.
    - 50% contado y 50% a 30 días.
    - Día 5 del mes siguiente.
    """

    company = models.ForeignKey(
        "accounts.Company",
        on_delete=models.PROTECT,
        related_name="payment_terms",
    )

    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)

    active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "name"],
                name="uq_payment_term_company_name",
            )
        ]
        ordering = ["name"]
        verbose_name = "Condición de pago"
        verbose_name_plural = "Condiciones de pago"

    def __str__(self):
        return self.name


class PaymentTermLine(TimeStampedModel):
    """
    Cada línea representa un vencimiento de una condición de pago.

    El importe puede expresarse como porcentaje o cantidad fija.
    La suma definitiva se validará al generar los vencimientos
    de una factura concreta.
    """

    INVOICE_DATE = "invoice_date"
    END_OF_MONTH = "end_of_month"
    FIXED_DAY = "fixed_day"

    CALCULATION_TYPES = [
        (INVOICE_DATE, "Días desde fecha de factura"),
        (END_OF_MONTH, "Días desde fin de mes"),
        (FIXED_DAY, "Día fijo del mes"),
    ]

    payment_term = models.ForeignKey(
        PaymentTerm,
        on_delete=models.CASCADE,
        related_name="lines",
    )

    sequence = models.PositiveSmallIntegerField(
        default=1,
        verbose_name="Orden",
    )

    calculation_type = models.CharField(
        max_length=20,
        choices=CALCULATION_TYPES,
        default=INVOICE_DATE,
        verbose_name="Cálculo de fecha",
    )

    days_after = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        verbose_name="Días",
        help_text=(
            "Días desde la fecha de factura o desde fin de mes."
        ),
    )

    fixed_day = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[
            MinValueValidator(1),
            MaxValueValidator(31),
        ],
        verbose_name="Día fijo del mes",
    )

    percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[
            MinValueValidator(Decimal("0.01")),
            MaxValueValidator(Decimal("100.00")),
        ],
        verbose_name="Porcentaje",
    )

    fixed_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[
            MinValueValidator(Decimal("0.01")),
        ],
        verbose_name="Importe fijo",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["payment_term", "sequence"],
                name="uq_payment_term_line_sequence",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        percentage__isnull=False,
                        fixed_amount__isnull=True,
                    )
                    | Q(
                        percentage__isnull=True,
                        fixed_amount__isnull=False,
                    )
                ),
                name="ck_payment_term_line_one_amount",
            ),
        ]
        ordering = ["sequence", "id"]
        verbose_name = "Plazo de pago"
        verbose_name_plural = "Plazos de pago"

    def clean(self):
        super().clean()

        errors = {}

        if self.calculation_type in [
            self.INVOICE_DATE,
            self.END_OF_MONTH,
        ]:
            if self.days_after is None:
                errors["days_after"] = (
                    "Debes indicar los días del vencimiento."
                )

            if self.fixed_day is not None:
                errors["fixed_day"] = (
                    "No debes indicar un día fijo para esta modalidad."
                )

        elif self.calculation_type == self.FIXED_DAY:
            if self.fixed_day is None:
                errors["fixed_day"] = (
                    "Debes indicar el día fijo del mes."
                )

            if self.days_after is not None:
                errors["days_after"] = (
                    "No debes indicar días para la modalidad de día fijo."
                )

        if self.percentage is None and self.fixed_amount is None:
            errors["percentage"] = (
                "Indica un porcentaje o un importe fijo."
            )

        if self.percentage is not None and self.fixed_amount is not None:
            errors["percentage"] = (
                "No puedes indicar porcentaje e importe fijo "
                "en la misma línea."
            )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.payment_term.name} - Vencimiento {self.sequence}"


class ContactPerson(TimeStampedModel):
    """
    Persona asociada a la ficha de un cliente o proveedor.

    No es un contacto comercial independiente. Sus operaciones
    comerciales pertenecen al Contact principal.
    """

    contact = models.ForeignKey(
        Contact,
        on_delete=models.PROTECT,
        related_name="persons",
    )

    name = models.CharField(max_length=150)
    position = models.CharField(max_length=120, blank=True)
    department = models.CharField(max_length=120, blank=True)

    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    mobile = models.CharField(max_length=40, blank=True)

    FUNCTIONS = [
        ("general", "Contacto general"),
        ("quotes", "Presupuestos"),
        ("orders", "Pedidos"),
        ("deliveries", "Entregas y recepciones"),
        ("invoices", "Facturas"),
        ("payments", "Cobros y pagos"),
        ("administration", "Administración"),
    ]

    functions = models.JSONField(default=list, blank=True)

    is_primary = models.BooleanField(default=False)
    active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-is_primary", "name"]
        verbose_name = "Persona de contacto"
        verbose_name_plural = "Personas de contacto"

    def __str__(self):
        return f"{self.name} ({self.contact.name})"
