
import re
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Sum

from apps.core.models import TimeStampedModel


# ============================================================
# VALIDACIÓN Y NORMALIZACIÓN DE IBAN
# ============================================================

iban_validator = RegexValidator(
    regex=r"^[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}$",
    message="Introduce un IBAN válido.",
)


def normalize_iban(value):
    if not value:
        return None

    return re.sub(r"\s+", "", value).upper()


def validate_iban_checksum(iban):
    """
    Comprueba el dígito de control internacional MOD-97 del IBAN.
    """
    if not iban:
        return

    rearranged = iban[4:] + iban[:4]
    remainder = 0

    for character in rearranged:
        if character.isdigit():
            remainder = (
                remainder * 10 + int(character)
            ) % 97
        else:
            number = str(ord(character) - 55)

            for digit in number:
                remainder = (
                    remainder * 10 + int(digit)
                ) % 97

    if remainder != 1:
        raise ValidationError(
            "El IBAN no supera la comprobación de sus dígitos de control."
        )


# ============================================================
# CUENTAS BANCARIAS
# ============================================================

class BankAccount(TimeStampedModel):
    """
    Cuenta bancaria perteneciente a una empresa.

    Se vincula a una cuenta contable y a un diario bancario
    de la misma empresa.
    """

    company = models.ForeignKey(
        "accounts.Company",
        on_delete=models.PROTECT,
        related_name="bank_accounts",
        verbose_name="Empresa",
    )

    name = models.CharField(
        max_length=120,
        verbose_name="Nombre de la cuenta",
    )

    bank_name = models.CharField(
        max_length=120,
        blank=True,
        verbose_name="Entidad bancaria",
    )

    account_holder = models.CharField(
        max_length=180,
        blank=True,
        verbose_name="Titular",
    )

    iban = models.CharField(
        max_length=34,
        null=True,
        blank=True,
        validators=[iban_validator],
        verbose_name="IBAN",
    )

    bic = models.CharField(
        max_length=11,
        blank=True,
        verbose_name="BIC / SWIFT",
    )

    currency = models.CharField(
        max_length=3,
        default="EUR",
        verbose_name="Moneda",
    )

    accounting_account = models.ForeignKey(
        "accounting.Account",
        on_delete=models.PROTECT,
        related_name="bank_accounts",
        verbose_name="Cuenta contable",
    )

    journal = models.ForeignKey(
        "accounting.Journal",
        on_delete=models.PROTECT,
        related_name="bank_accounts",
        verbose_name="Diario bancario",
    )

    is_default_for_receipts = models.BooleanField(
        default=False,
        verbose_name="Cuenta predeterminada para cobros",
    )

    is_default_for_payments = models.BooleanField(
        default=False,
        verbose_name="Cuenta predeterminada para pagos",
    )

    active = models.BooleanField(
        default=True,
        verbose_name="Activa",
    )

    notes = models.TextField(
        blank=True,
        verbose_name="Observaciones",
    )

    class Meta:
        ordering = ["name", "id"]

        constraints = [
            models.UniqueConstraint(
                fields=["company", "iban"],
                name="uq_bank_account_company_iban",
            ),
        ]

        indexes = [
            models.Index(
                fields=["company", "active"],
                name="idx_bank_company_active",
            ),
        ]

        verbose_name = "Cuenta bancaria"
        verbose_name_plural = "Cuentas bancarias"

    def clean_fields(self, exclude=None):
        self.iban = normalize_iban(self.iban)

        if self.bic:
            self.bic = re.sub(r"\s+", "", self.bic).upper()

        if self.currency:
            self.currency = self.currency.strip().upper()

        super().clean_fields(exclude=exclude)

    def clean(self):
        super().clean()

        errors = {}

        if self.iban:
            try:
                validate_iban_checksum(self.iban)
            except ValidationError as exc:
                errors["iban"] = exc.messages

        if (
            self.accounting_account_id
            and self.company_id
        ):
            account = self.accounting_account

            if account.company_id != self.company_id:
                errors["accounting_account"] = (
                    "La cuenta contable pertenece a otra empresa."
                )

            elif not account.active:
                errors["accounting_account"] = (
                    "La cuenta contable está inactiva."
                )

            elif account.is_group:
                errors["accounting_account"] = (
                    "No puedes asociar una cuenta de grupo."
                )

            elif account.account_type != "asset":
                errors["accounting_account"] = (
                    "La cuenta bancaria debe utilizar "
                    "una cuenta contable de activo."
                )

        if self.journal_id and self.company_id:
            journal = self.journal

            if journal.company_id != self.company_id:
                errors["journal"] = (
                    "El diario pertenece a otra empresa."
                )

            elif not journal.active:
                errors["journal"] = (
                    "El diario está inactivo."
                )

            elif journal.journal_type != "bank":
                errors["journal"] = (
                    "Debes seleccionar un diario de tipo bancos."
                )

        if (
            self.is_default_for_receipts
            or self.is_default_for_payments
        ) and not self.active:
            errors["active"] = (
                "Una cuenta bancaria inactiva no puede "
                "ser predeterminada."
            )

        if self.company_id and self.active:
            others = BankAccount.objects.filter(
                company_id=self.company_id,
                active=True,
            ).exclude(pk=self.pk)

            if (
                self.is_default_for_receipts
                and others.filter(
                    is_default_for_receipts=True
                ).exists()
            ):
                errors["is_default_for_receipts"] = (
                    "La empresa ya tiene otra cuenta "
                    "predeterminada para cobros."
                )

            if (
                self.is_default_for_payments
                and others.filter(
                    is_default_for_payments=True
                ).exists()
            ):
                errors["is_default_for_payments"] = (
                    "La empresa ya tiene otra cuenta "
                    "predeterminada para pagos."
                )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.iban = normalize_iban(self.iban)

        if self.bic:
            self.bic = re.sub(r"\s+", "", self.bic).upper()

        if self.currency:
            self.currency = self.currency.strip().upper()

        self.full_clean()

        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} - {self.company.name}"


# ============================================================
# CAJAS
# ============================================================

class CashRegister(TimeStampedModel):
    """
    Caja de efectivo perteneciente a una empresa.

    Se vincula a una cuenta contable y a un diario de caja.
    """

    company = models.ForeignKey(
        "accounts.Company",
        on_delete=models.PROTECT,
        related_name="cash_registers",
        verbose_name="Empresa",
    )

    name = models.CharField(
        max_length=120,
        verbose_name="Nombre de la caja",
    )

    location = models.CharField(
        max_length=180,
        blank=True,
        verbose_name="Ubicación",
    )

    currency = models.CharField(
        max_length=3,
        default="EUR",
        verbose_name="Moneda",
    )

    accounting_account = models.ForeignKey(
        "accounting.Account",
        on_delete=models.PROTECT,
        related_name="cash_registers",
        verbose_name="Cuenta contable",
    )

    journal = models.ForeignKey(
        "accounting.Journal",
        on_delete=models.PROTECT,
        related_name="cash_registers",
        verbose_name="Diario de caja",
    )

    is_default_for_receipts = models.BooleanField(
        default=False,
        verbose_name="Caja predeterminada para cobros",
    )

    is_default_for_payments = models.BooleanField(
        default=False,
        verbose_name="Caja predeterminada para pagos",
    )

    active = models.BooleanField(
        default=True,
        verbose_name="Activa",
    )

    notes = models.TextField(
        blank=True,
        verbose_name="Observaciones",
    )

    class Meta:
        ordering = ["name", "id"]

        constraints = [
            models.UniqueConstraint(
                fields=["company", "name"],
                name="uq_cash_register_company_name",
            ),
        ]

        indexes = [
            models.Index(
                fields=["company", "active"],
                name="idx_cash_company_active",
            ),
        ]

        verbose_name = "Caja"
        verbose_name_plural = "Cajas"

    def clean_fields(self, exclude=None):
        if self.currency:
            self.currency = self.currency.strip().upper()

        super().clean_fields(exclude=exclude)

    def clean(self):
        super().clean()

        errors = {}

        if (
            self.accounting_account_id
            and self.company_id
        ):
            account = self.accounting_account

            if account.company_id != self.company_id:
                errors["accounting_account"] = (
                    "La cuenta contable pertenece a otra empresa."
                )

            elif not account.active:
                errors["accounting_account"] = (
                    "La cuenta contable está inactiva."
                )

            elif account.is_group:
                errors["accounting_account"] = (
                    "No puedes asociar una cuenta de grupo."
                )

            elif account.account_type != "asset":
                errors["accounting_account"] = (
                    "La caja debe utilizar una cuenta "
                    "contable de activo."
                )

        if self.journal_id and self.company_id:
            journal = self.journal

            if journal.company_id != self.company_id:
                errors["journal"] = (
                    "El diario pertenece a otra empresa."
                )

            elif not journal.active:
                errors["journal"] = (
                    "El diario está inactivo."
                )

            elif journal.journal_type != "cash":
                errors["journal"] = (
                    "Debes seleccionar un diario de tipo caja."
                )

        if (
            self.is_default_for_receipts
            or self.is_default_for_payments
        ) and not self.active:
            errors["active"] = (
                "Una caja inactiva no puede ser predeterminada."
            )

        if self.company_id and self.active:
            others = CashRegister.objects.filter(
                company_id=self.company_id,
                active=True,
            ).exclude(pk=self.pk)

            if (
                self.is_default_for_receipts
                and others.filter(
                    is_default_for_receipts=True
                ).exists()
            ):
                errors["is_default_for_receipts"] = (
                    "La empresa ya tiene otra caja "
                    "predeterminada para cobros."
                )

            if (
                self.is_default_for_payments
                and others.filter(
                    is_default_for_payments=True
                ).exists()
            ):
                errors["is_default_for_payments"] = (
                    "La empresa ya tiene otra caja "
                    "predeterminada para pagos."
                )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if self.currency:
            self.currency = self.currency.strip().upper()

        self.full_clean()

        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} - {self.company.name}"


# ============================================================
# NUMERACIÓN DE COBROS
# ============================================================

class SalesPaymentSequence(TimeStampedModel):
    """
    Secuencia de numeración de cobros independiente
    por empresa y ejercicio.
    """

    company = models.ForeignKey(
        "accounts.Company",
        on_delete=models.PROTECT,
        related_name="sales_payment_sequences",
        verbose_name="Empresa",
    )

    year = models.PositiveSmallIntegerField(
        verbose_name="Ejercicio",
    )

    prefix = models.CharField(
        max_length=12,
        default="COB",
        verbose_name="Prefijo",
    )

    next_number = models.PositiveIntegerField(
        default=1,
        verbose_name="Siguiente número",
    )

    padding = models.PositiveSmallIntegerField(
        default=6,
        verbose_name="Longitud de numeración",
    )

    active = models.BooleanField(
        default=True,
        verbose_name="Activa",
    )

    class Meta:
        ordering = ["company_id", "year"]

        constraints = [
            models.UniqueConstraint(
                fields=["company", "year"],
                name="uq_sales_payment_seq_company_year",
            ),
        ]

        verbose_name = "Secuencia de cobros"
        verbose_name_plural = "Secuencias de cobros"

    def clean(self):
        super().clean()

        errors = {}

        if self.year and not 2000 <= self.year <= 2200:
            errors["year"] = (
                "El ejercicio de numeración no es válido."
            )

        if not self.prefix or not self.prefix.strip():
            errors["prefix"] = (
                "El prefijo de numeración es obligatorio."
            )

        if self.next_number < 1:
            errors["next_number"] = (
                "El siguiente número debe ser positivo."
            )

        if not 1 <= self.padding <= 12:
            errors["padding"] = (
                "La longitud de numeración debe estar entre 1 y 12."
            )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if self.prefix:
            self.prefix = self.prefix.strip().upper()

        self.full_clean()

        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.prefix}/{self.year}"


# ============================================================
# COBROS DE CLIENTES
# ============================================================

class SalesPayment(TimeStampedModel):
    """
    Cobro recibido de un cliente.

    Puede aplicarse a uno o varios vencimientos. La parte
    todavía no aplicada constituye un anticipo disponible.

    El asiento de entrada de dinero se registra en
    journal_entry. Las aplicaciones posteriores del anticipo
    generan sus propios asientos desde los servicios.
    """

    METHOD_TRANSFER = "transfer"
    METHOD_DIRECT_DEBIT = "direct_debit"
    METHOD_CASH = "cash"
    METHOD_CARD = "card"
    METHOD_CHEQUE = "cheque"
    METHOD_OTHER = "other"

    PAYMENT_METHOD_CHOICES = [
        (METHOD_TRANSFER, "Transferencia"),
        (METHOD_DIRECT_DEBIT, "Domiciliación bancaria"),
        (METHOD_CASH, "Efectivo"),
        (METHOD_CARD, "Tarjeta"),
        (METHOD_CHEQUE, "Cheque"),
        (METHOD_OTHER, "Otros"),
    ]

    STATUS_DRAFT = "draft"
    STATUS_POSTED = "posted"
    STATUS_CANCELLED = "cancelled"

    STATUS_CHOICES = [
        (STATUS_DRAFT, "Borrador"),
        (STATUS_POSTED, "Contabilizado"),
        (STATUS_CANCELLED, "Anulado"),
    ]

    company = models.ForeignKey(
        "accounts.Company",
        on_delete=models.PROTECT,
        related_name="sales_payments",
        verbose_name="Empresa",
    )

    customer = models.ForeignKey(
        "contacts.Contact",
        on_delete=models.PROTECT,
        related_name="sales_payments",
        verbose_name="Cliente",
    )

    number = models.CharField(
        max_length=40,
        verbose_name="Número de cobro",
    )

    payment_date = models.DateField(
        verbose_name="Fecha de cobro",
    )

    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        verbose_name="Importe",
    )

    payment_method = models.CharField(
        max_length=20,
        choices=PAYMENT_METHOD_CHOICES,
        default=METHOD_TRANSFER,
        verbose_name="Forma de cobro",
    )

    bank_account = models.ForeignKey(
        BankAccount,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="sales_payments",
        verbose_name="Cuenta bancaria",
    )

    cash_register = models.ForeignKey(
        CashRegister,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="sales_payments",
        verbose_name="Caja",
    )

    reference = models.CharField(
        max_length=120,
        blank=True,
        verbose_name="Referencia",
    )

    notes = models.TextField(
        blank=True,
        verbose_name="Observaciones",
    )

    status = models.CharField(
        max_length=12,
        choices=STATUS_CHOICES,
        default=STATUS_DRAFT,
        verbose_name="Estado",
    )

    journal_entry = models.ForeignKey(
        "accounting.JournalEntry",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="sales_payments",
        verbose_name="Asiento contable del cobro",
    )

    reversal_entry = models.ForeignKey(
        "accounting.JournalEntry",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="sales_payment_reversals",
        verbose_name="Asiento de reversión",
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_sales_payments",
        verbose_name="Creado por",
    )

    class Meta:
        ordering = ["-payment_date", "-id"]

        constraints = [
            models.UniqueConstraint(
                fields=["company", "number"],
                name="uq_sales_payment_company_number",
            ),
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="ck_sales_payment_amount_positive",
            ),
        ]

        indexes = [
            models.Index(
                fields=["company", "payment_date"],
                name="idx_sales_pay_company_date",
            ),
            models.Index(
                fields=["company", "status"],
                name="idx_sales_pay_company_status",
            ),
            models.Index(
                fields=["company", "customer"],
                name="idx_sales_pay_company_customer",
            ),
        ]

        verbose_name = "Cobro de cliente"
        verbose_name_plural = "Cobros de clientes"

    def clean(self):
        super().clean()

        errors = {}

        if self.number:
            self.number = self.number.strip().upper()

        if self.amount is not None:
            if self.amount <= Decimal("0.00"):
                errors["amount"] = (
                    "El importe del cobro debe ser mayor que cero."
                )

            elif self.amount != self.amount.quantize(
                Decimal("0.01")
            ):
                errors["amount"] = (
                    "El importe del cobro no puede tener "
                    "más de dos decimales."
                )

        if self.company_id and self.customer_id:
            if self.customer.company_id != self.company_id:
                errors["customer"] = (
                    "El cliente pertenece a otra empresa."
                )

        if bool(self.bank_account_id) == bool(self.cash_register_id):
            errors["bank_account"] = (
                "Debes seleccionar una cuenta bancaria o una caja, "
                "pero no ambas."
            )
            errors["cash_register"] = (
                "Debes seleccionar una cuenta bancaria o una caja, "
                "pero no ambas."
            )

        if self.bank_account_id:
            account = self.bank_account

            if self.company_id and account.company_id != self.company_id:
                errors["bank_account"] = (
                    "La cuenta bancaria pertenece a otra empresa."
                )

            elif not account.active:
                errors["bank_account"] = (
                    "La cuenta bancaria está inactiva."
                )

            if self.payment_method == self.METHOD_CASH:
                errors["payment_method"] = (
                    "Los cobros en efectivo deben utilizar una caja."
                )

        if self.cash_register_id:
            register = self.cash_register

            if self.company_id and register.company_id != self.company_id:
                errors["cash_register"] = (
                    "La caja pertenece a otra empresa."
                )

            elif not register.active:
                errors["cash_register"] = (
                    "La caja está inactiva."
                )

            if self.payment_method != self.METHOD_CASH:
                errors["payment_method"] = (
                    "Para utilizar una caja, la forma de cobro "
                    "debe ser efectivo."
                )

        if self.journal_entry_id:
            if self.company_id and (
                self.journal_entry.company_id != self.company_id
            ):
                errors["journal_entry"] = (
                    "El asiento pertenece a otra empresa."
                )

        if self.reversal_entry_id:
            if self.company_id and (
                self.reversal_entry.company_id != self.company_id
            ):
                errors["reversal_entry"] = (
                    "El asiento de reversión pertenece a otra empresa."
                )

        if self.status == self.STATUS_DRAFT:
            if self.journal_entry_id or self.reversal_entry_id:
                errors["status"] = (
                    "Un cobro en borrador no puede tener "
                    "asientos contables."
                )

        elif self.status == self.STATUS_POSTED:
            if not self.journal_entry_id:
                errors["journal_entry"] = (
                    "Un cobro contabilizado debe tener "
                    "su asiento contable."
                )

            if self.reversal_entry_id:
                errors["status"] = (
                    "Un cobro contabilizado no puede tener "
                    "un asiento de reversión."
                )

        elif self.status == self.STATUS_CANCELLED:
            if not self.journal_entry_id:
                errors["journal_entry"] = (
                    "No se puede anular un cobro que nunca "
                    "se ha contabilizado."
                )

            if not self.reversal_entry_id:
                errors["reversal_entry"] = (
                    "Un cobro anulado debe tener su asiento "
                    "de reversión."
                )

        if errors:
            raise ValidationError(errors)

    @property
    def allocated_amount(self):
        """
        Importe total asignado a vencimientos.

        Incluye las asignaciones iniciales y las aplicaciones
        posteriores de anticipos.
        """
        result = self.allocations.aggregate(
            total=Sum("amount")
        )

        return result["total"] or Decimal("0.00")

    @property
    def unallocated_amount(self):
        """
        Saldo del cobro todavía no aplicado.

        El servicio de cobros deberá impedir que las asignaciones
        superen el importe recibido.
        """
        return self.amount - self.allocated_amount

    @property
    def is_advance(self):
        return (
            self.status == self.STATUS_POSTED
            and self.unallocated_amount > Decimal("0.00")
        )

    def save(self, *args, **kwargs):
        if self.number:
            self.number = self.number.strip().upper()

        self.full_clean()

        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.number} - {self.customer}"


# ============================================================
# ASIGNACIONES DE COBROS A VENCIMIENTOS
# ============================================================

class SalesPaymentAllocation(TimeStampedModel):
    """
    Asignación de una parte de un cobro a un vencimiento.

    Si application_entry está vacío, la asignación forma
    parte del asiento inicial del cobro.

    Si application_entry contiene un asiento, representa
    una aplicación posterior de un anticipo y ese asiento
    registra el movimiento entre anticipos y clientes.
    """

    payment = models.ForeignKey(
        SalesPayment,
        on_delete=models.PROTECT,
        related_name="allocations",
        verbose_name="Cobro",
    )

    due_date = models.ForeignKey(
        "sales.SalesDueDate",
        on_delete=models.PROTECT,
        related_name="payment_allocations",
        verbose_name="Vencimiento",
    )

    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        verbose_name="Importe aplicado",
    )

    application_entry = models.ForeignKey(
        "accounting.JournalEntry",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="sales_payment_allocations",
        verbose_name="Asiento de aplicación del anticipo",
    )

    class Meta:
        ordering = ["payment_id", "id"]

        constraints = [
            models.UniqueConstraint(
                fields=["payment", "due_date"],
                name="uq_sales_pay_alloc_payment_due",
            ),
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="ck_sales_pay_alloc_amount_positive",
            ),
        ]

        indexes = [
            models.Index(
                fields=["due_date"],
                name="idx_sales_pay_alloc_due",
            ),
        ]

        verbose_name = "Asignación de cobro"
        verbose_name_plural = "Asignaciones de cobros"

    def clean(self):
        super().clean()

        errors = {}

        if self.amount is not None:
            if self.amount <= Decimal("0.00"):
                errors["amount"] = (
                    "El importe aplicado debe ser mayor que cero."
                )

            elif self.amount != self.amount.quantize(
                Decimal("0.01")
            ):
                errors["amount"] = (
                    "El importe aplicado no puede tener "
                    "más de dos decimales."
                )

        if self.payment_id and self.due_date_id:
            payment = self.payment
            due_date = self.due_date
            invoice = due_date.invoice

            if payment.company_id != due_date.company_id:
                errors["due_date"] = (
                    "El vencimiento pertenece a otra empresa."
                )

            if invoice.company_id != payment.company_id:
                errors["due_date"] = (
                    "La factura pertenece a otra empresa."
                )

            if invoice.customer_id != payment.customer_id:
                errors["due_date"] = (
                    "El vencimiento pertenece a una factura "
                    "de otro cliente."
                )

            if invoice.document_type != "invoice":
                errors["due_date"] = (
                    "El vencimiento no pertenece a una factura."
                )

            if invoice.status != "posted":
                errors["due_date"] = (
                    "Solo se pueden cobrar vencimientos "
                    "de facturas contabilizadas."
                )

            if payment.status == SalesPayment.STATUS_CANCELLED:
                errors["payment"] = (
                    "No se pueden modificar asignaciones "
                    "de un cobro anulado."
                )

            if payment.status == SalesPayment.STATUS_DRAFT:
                if self.application_entry_id:
                    errors["application_entry"] = (
                        "Un cobro en borrador no puede tener "
                        "asientos de aplicación de anticipos."
                    )

            elif payment.status == SalesPayment.STATUS_POSTED:
                if self.pk is None and not self.application_entry_id:
                    errors["application_entry"] = (
                        "Una asignación nueva sobre un cobro "
                        "contabilizado debe tener su asiento "
                        "de aplicación del anticipo."
                    )

                if self.pk is not None:
                    previous = (
                        SalesPaymentAllocation.objects
                        .filter(pk=self.pk)
                        .first()
                    )

                    if previous:
                        if (
                            previous.payment_id != self.payment_id
                            or previous.due_date_id != self.due_date_id
                            or previous.amount != self.amount
                        ):
                            errors["amount"] = (
                                "No se pueden modificar asignaciones "
                                "ya guardadas de un cobro contabilizado."
                            )

                        if (
                            previous.application_entry_id
                            != self.application_entry_id
                        ):
                            errors["application_entry"] = (
                                "No se puede cambiar el asiento "
                                "de una asignación contabilizada."
                            )

            if self.application_entry_id:
                entry = self.application_entry

                if entry.company_id != payment.company_id:
                    errors["application_entry"] = (
                        "El asiento de aplicación pertenece "
                        "a otra empresa."
                    )

                if not entry.posted:
                    errors["application_entry"] = (
                        "El asiento de aplicación debe estar contabilizado."
                    )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()

        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.payment.status != SalesPayment.STATUS_DRAFT:
            raise ValidationError(
                "No se pueden eliminar asignaciones de un cobro "
                "contabilizado o anulado."
            )

        return super().delete(*args, **kwargs)

    def __str__(self):
        return (
            f"{self.payment.number} - "
            f"{self.due_date.invoice.number} - "
            f"{self.amount:.2f}"
        )


# ============================================================
# NUMERACIÓN DE PAGOS A PROVEEDORES
# ============================================================

class PurchasePaymentSequence(TimeStampedModel):
    """
    Secuencia de numeración de pagos a proveedores,
    independiente por empresa y ejercicio.
    """

    company = models.ForeignKey(
        "accounts.Company",
        on_delete=models.PROTECT,
        related_name="purchase_payment_sequences",
        verbose_name="Empresa",
    )

    year = models.PositiveSmallIntegerField(
        verbose_name="Ejercicio",
    )

    prefix = models.CharField(
        max_length=12,
        default="PAG",
        verbose_name="Prefijo",
    )

    next_number = models.PositiveIntegerField(
        default=1,
        verbose_name="Siguiente número",
    )

    padding = models.PositiveSmallIntegerField(
        default=6,
        verbose_name="Longitud de numeración",
    )

    active = models.BooleanField(
        default=True,
        verbose_name="Activa",
    )

    class Meta:
        ordering = ["company_id", "year"]

        constraints = [
            models.UniqueConstraint(
                fields=["company", "year"],
                name="uq_purchase_payment_seq_company_year",
            ),
        ]

        verbose_name = "Secuencia de pagos a proveedores"
        verbose_name_plural = "Secuencias de pagos a proveedores"

    def clean(self):
        super().clean()

        errors = {}

        if self.year and not 2000 <= self.year <= 2200:
            errors["year"] = (
                "El ejercicio de numeración no es válido."
            )

        if not self.prefix or not self.prefix.strip():
            errors["prefix"] = (
                "El prefijo de numeración es obligatorio."
            )

        if self.next_number < 1:
            errors["next_number"] = (
                "El siguiente número debe ser positivo."
            )

        if not 1 <= self.padding <= 12:
            errors["padding"] = (
                "La longitud de numeración debe estar "
                "entre 1 y 12."
            )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if self.prefix:
            self.prefix = self.prefix.strip().upper()

        self.full_clean()

        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.prefix}/{self.year}"

# ============================================================
# PAGOS A PROVEEDORES
# ============================================================

class PurchasePayment(TimeStampedModel):
    """
    Pago realizado a un proveedor.

    Puede aplicarse a uno o varios vencimientos de facturas
    de compra. La parte todavía no aplicada constituye un
    anticipo disponible para futuras facturas.
    """

    METHOD_TRANSFER = "transfer"
    METHOD_DIRECT_DEBIT = "direct_debit"
    METHOD_CASH = "cash"
    METHOD_CARD = "card"
    METHOD_CHEQUE = "cheque"
    METHOD_OTHER = "other"

    PAYMENT_METHOD_CHOICES = [
        (METHOD_TRANSFER, "Transferencia"),
        (METHOD_DIRECT_DEBIT, "Domiciliación bancaria"),
        (METHOD_CASH, "Efectivo"),
        (METHOD_CARD, "Tarjeta"),
        (METHOD_CHEQUE, "Cheque"),
        (METHOD_OTHER, "Otros"),
    ]

    STATUS_DRAFT = "draft"
    STATUS_POSTED = "posted"
    STATUS_CANCELLED = "cancelled"

    STATUS_CHOICES = [
        (STATUS_DRAFT, "Borrador"),
        (STATUS_POSTED, "Contabilizado"),
        (STATUS_CANCELLED, "Anulado"),
    ]

    company = models.ForeignKey(
        "accounts.Company",
        on_delete=models.PROTECT,
        related_name="purchase_payments",
        verbose_name="Empresa",
    )

    supplier = models.ForeignKey(
        "contacts.Contact",
        on_delete=models.PROTECT,
        related_name="purchase_payments",
        verbose_name="Proveedor",
    )

    number = models.CharField(
        max_length=40,
        verbose_name="Número de pago",
    )

    payment_date = models.DateField(
        verbose_name="Fecha de pago",
    )

    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        verbose_name="Importe",
    )

    payment_method = models.CharField(
        max_length=20,
        choices=PAYMENT_METHOD_CHOICES,
        default=METHOD_TRANSFER,
        verbose_name="Forma de pago",
    )

    bank_account = models.ForeignKey(
        BankAccount,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="purchase_payments",
        verbose_name="Cuenta bancaria",
    )

    cash_register = models.ForeignKey(
        CashRegister,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="purchase_payments",
        verbose_name="Caja",
    )

    reference = models.CharField(
        max_length=120,
        blank=True,
        verbose_name="Referencia",
    )

    notes = models.TextField(
        blank=True,
        verbose_name="Observaciones",
    )

    status = models.CharField(
        max_length=12,
        choices=STATUS_CHOICES,
        default=STATUS_DRAFT,
        verbose_name="Estado",
    )

    journal_entry = models.ForeignKey(
        "accounting.JournalEntry",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="purchase_payments",
        verbose_name="Asiento contable del pago",
    )

    reversal_entry = models.ForeignKey(
        "accounting.JournalEntry",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="purchase_payment_reversals",
        verbose_name="Asiento de reversión",
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_purchase_payments",
        verbose_name="Creado por",
    )

    class Meta:
        ordering = ["-payment_date", "-id"]

        constraints = [
            models.UniqueConstraint(
                fields=["company", "number"],
                name="uq_purchase_payment_company_number",
            ),
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="ck_purchase_payment_amount_positive",
            ),
        ]

        indexes = [
            models.Index(
                fields=["company", "payment_date"],
                name="idx_purchase_pay_company_date",
            ),
            models.Index(
                fields=["company", "status"],
                name="idx_ppay_comp_status",
            ),
            models.Index(
                fields=["company", "supplier"],
                name="idx_ppay_comp_supp",
            ),
        ]

        verbose_name = "Pago a proveedor"
        verbose_name_plural = "Pagos a proveedores"

    def clean(self):
        super().clean()

        errors = {}

        if self.number:
            self.number = self.number.strip().upper()

        if self.amount is not None:
            if self.amount <= Decimal("0.00"):
                errors["amount"] = (
                    "El importe del pago debe ser mayor que cero."
                )

            elif self.amount != self.amount.quantize(
                Decimal("0.01")
            ):
                errors["amount"] = (
                    "El importe del pago no puede tener "
                    "más de dos decimales."
                )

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
                    "del pago y estar clasificado como proveedor."
                )

        if bool(self.bank_account_id) == bool(self.cash_register_id):
            errors["bank_account"] = (
                "Debes seleccionar una cuenta bancaria o una caja, "
                "pero no ambas."
            )
            errors["cash_register"] = (
                "Debes seleccionar una cuenta bancaria o una caja, "
                "pero no ambas."
            )

        if self.bank_account_id:
            account = self.bank_account

            if self.company_id and account.company_id != self.company_id:
                errors["bank_account"] = (
                    "La cuenta bancaria pertenece a otra empresa."
                )

            elif not account.active:
                errors["bank_account"] = (
                    "La cuenta bancaria está inactiva."
                )

            if self.payment_method == self.METHOD_CASH:
                errors["payment_method"] = (
                    "Los pagos en efectivo deben utilizar una caja."
                )

        if self.cash_register_id:
            register = self.cash_register

            if self.company_id and register.company_id != self.company_id:
                errors["cash_register"] = (
                    "La caja pertenece a otra empresa."
                )

            elif not register.active:
                errors["cash_register"] = (
                    "La caja está inactiva."
                )

            if self.payment_method != self.METHOD_CASH:
                errors["payment_method"] = (
                    "Para utilizar una caja, la forma de pago "
                    "debe ser efectivo."
                )

        if self.journal_entry_id:
            if self.company_id and (
                self.journal_entry.company_id != self.company_id
            ):
                errors["journal_entry"] = (
                    "El asiento pertenece a otra empresa."
                )

        if self.reversal_entry_id:
            if self.company_id and (
                self.reversal_entry.company_id != self.company_id
            ):
                errors["reversal_entry"] = (
                    "El asiento de reversión pertenece a otra empresa."
                )

        if self.status == self.STATUS_DRAFT:
            if self.journal_entry_id or self.reversal_entry_id:
                errors["status"] = (
                    "Un pago en borrador no puede tener "
                    "asientos contables."
                )

        elif self.status == self.STATUS_POSTED:
            if not self.journal_entry_id:
                errors["journal_entry"] = (
                    "Un pago contabilizado debe tener "
                    "su asiento contable."
                )

            if self.reversal_entry_id:
                errors["status"] = (
                    "Un pago contabilizado no puede tener "
                    "un asiento de reversión."
                )

        elif self.status == self.STATUS_CANCELLED:
            if not self.journal_entry_id:
                errors["journal_entry"] = (
                    "No se puede anular un pago que nunca "
                    "se ha contabilizado."
                )

            if not self.reversal_entry_id:
                errors["reversal_entry"] = (
                    "Un pago anulado debe tener su asiento "
                    "de reversión."
                )

        if errors:
            raise ValidationError(errors)

    @property
    def allocated_amount(self):
        """
        Importe total asignado a vencimientos.
        """
        result = self.allocations.aggregate(
            total=Sum("amount")
        )

        return result["total"] or Decimal("0.00")

    @property
    def unallocated_amount(self):
        """
        Saldo del pago todavía no aplicado.
        """
        return self.amount - self.allocated_amount

    @property
    def is_advance(self):
        return (
            self.status == self.STATUS_POSTED
            and self.unallocated_amount > Decimal("0.00")
        )

    def save(self, *args, **kwargs):
        if self.number:
            self.number = self.number.strip().upper()

        self.full_clean()

        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.number} - {self.supplier}"



# ============================================================
# ASIGNACIONES DE PAGOS A VENCIMIENTOS DE PROVEEDORES
# ============================================================

class PurchasePaymentAllocation(TimeStampedModel):
    """
    Asignación de una parte de un pago a un vencimiento
    de una factura de compra.

    Si application_entry está vacío, la asignación forma
    parte del asiento inicial del pago.

    Si application_entry contiene un asiento, representa
    una aplicación posterior de un anticipo a proveedor.
    """

    payment = models.ForeignKey(
        PurchasePayment,
        on_delete=models.PROTECT,
        related_name="allocations",
        verbose_name="Pago",
    )

    due_date = models.ForeignKey(
        "purchases.PurchaseDueDate",
        on_delete=models.PROTECT,
        related_name="payment_allocations",
        verbose_name="Vencimiento",
    )

    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        verbose_name="Importe aplicado",
    )

    application_entry = models.ForeignKey(
        "accounting.JournalEntry",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="purchase_payment_allocations",
        verbose_name="Asiento de aplicación del anticipo",
    )

    class Meta:
        ordering = ["payment_id", "id"]

        constraints = [
            models.UniqueConstraint(
                fields=["payment", "due_date"],
                name="uq_ppay_alloc_payment_due",
            ),
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="ck_ppay_alloc_amount_positive",
            ),
        ]

        indexes = [
            models.Index(
                fields=["due_date"],
                name="idx_ppay_alloc_due",
            ),
        ]

        verbose_name = "Asignación de pago"
        verbose_name_plural = "Asignaciones de pagos"

    def clean(self):
        super().clean()

        errors = {}

        if self.amount is not None:
            if self.amount <= Decimal("0.00"):
                errors["amount"] = (
                    "El importe aplicado debe ser mayor que cero."
                )

            elif self.amount != self.amount.quantize(
                Decimal("0.01")
            ):
                errors["amount"] = (
                    "El importe aplicado no puede tener "
                    "más de dos decimales."
                )

        if self.payment_id and self.due_date_id:
            payment = self.payment
            due_date = self.due_date
            invoice = due_date.invoice

            if payment.company_id != due_date.company_id:
                errors["due_date"] = (
                    "El vencimiento pertenece a otra empresa."
                )

            if invoice.company_id != payment.company_id:
                errors["due_date"] = (
                    "La factura pertenece a otra empresa."
                )

            if invoice.supplier_id != payment.supplier_id:
                errors["due_date"] = (
                    "El vencimiento pertenece a una factura "
                    "de otro proveedor."
                )

            if invoice.document_type != "bill":
                errors["due_date"] = (
                    "El vencimiento no pertenece a una "
                    "factura de compra."
                )

            if invoice.status != "posted":
                errors["due_date"] = (
                    "Solo se pueden pagar vencimientos "
                    "de facturas de compra contabilizadas."
                )

            if payment.status == PurchasePayment.STATUS_CANCELLED:
                errors["payment"] = (
                    "No se pueden modificar asignaciones "
                    "de un pago anulado."
                )

            if payment.status == PurchasePayment.STATUS_DRAFT:
                if self.application_entry_id:
                    errors["application_entry"] = (
                        "Un pago en borrador no puede tener "
                        "asientos de aplicación de anticipos."
                    )

            elif payment.status == PurchasePayment.STATUS_POSTED:
                if self.pk is None and not self.application_entry_id:
                    errors["application_entry"] = (
                        "Una asignación nueva sobre un pago "
                        "contabilizado debe tener su asiento "
                        "de aplicación del anticipo."
                    )

                if self.pk is not None:
                    previous = (
                        PurchasePaymentAllocation.objects
                        .filter(pk=self.pk)
                        .first()
                    )

                    if previous:
                        if (
                            previous.payment_id != self.payment_id
                            or previous.due_date_id != self.due_date_id
                            or previous.amount != self.amount
                        ):
                            errors["amount"] = (
                                "No se pueden modificar asignaciones "
                                "ya guardadas de un pago contabilizado."
                            )

                        if previous.application_entry_id:
                            if (
                                previous.application_entry_id
                                != self.application_entry_id
                            ):
                                errors["application_entry"] = (
                                    "No se puede cambiar el asiento "
                                    "de una asignación contabilizada."
                                )
                        elif not self.application_entry_id:
                            errors["application_entry"] = (
                                "La asignación de un pago contabilizado "
                                "debe tener su asiento contable."
                            )

            if self.application_entry_id:
                entry = self.application_entry

                if entry.company_id != payment.company_id:
                    errors["application_entry"] = (
                        "El asiento de aplicación pertenece "
                        "a otra empresa."
                    )

                if not entry.posted:
                    errors["application_entry"] = (
                        "El asiento de aplicación debe estar contabilizado."
                    )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()

        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.payment.status != PurchasePayment.STATUS_DRAFT:
            raise ValidationError(
                "No se pueden eliminar asignaciones de un pago "
                "contabilizado o anulado."
            )

        return super().delete(*args, **kwargs)

    def __str__(self):
        return (
            f"{self.payment.number} - "
            f"{self.due_date.invoice.number} - "
            f"{self.amount:.2f}"
        )
