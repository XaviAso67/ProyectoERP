
from django.db import models
from django.db.models import Q
from django.core.validators import MinValueValidator

from apps.core.models import TimeStampedModel


# ============================================================
# CUENTAS CONTABLES DE CADA EMPRESA
# ============================================================

class Account(TimeStampedModel):

    ACCOUNT_TYPES = [
        ("asset", "Activo"),
        ("liability", "Pasivo"),
        ("equity", "Patrimonio neto"),
        ("income", "Ingresos"),
        ("expense", "Gastos"),
        ("other", "Otros"),
    ]

    NORMAL_BALANCES = [
        ("debit", "Deudor"),
        ("credit", "Acreedor"),
        ("variable", "Variable"),
    ]

    company = models.ForeignKey(
        "accounts.Company",
        on_delete=models.PROTECT,
        related_name="accounts",
    )

    source_chart_account = models.ForeignKey(
        "accounting.ChartOfAccountsAccount",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="company_accounts",
        verbose_name="Cuenta de origen del plan maestro",
    )

    parent = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="children",
    )

    code = models.CharField(max_length=20)
    name = models.CharField(max_length=180)
    description = models.TextField(blank=True)

    account_type = models.CharField(
        max_length=20,
        choices=ACCOUNT_TYPES,
        default="other",
    )

    normal_balance = models.CharField(
        max_length=10,
        choices=NORMAL_BALANCES,
        default="variable",
    )

    is_group = models.BooleanField(default=False)
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "code"],
                name="uq_account_company_co" \
                "de",
            ),
        ]

        ordering = ["code"]

        verbose_name = "Cuenta contable"
        verbose_name_plural = "Cuentas contables"

    def __str__(self):
        return f"{self.code} - {self.name}"


# ============================================================
# DIARIOS CONTABLES
# ============================================================

class Journal(TimeStampedModel):

    JOURNAL_TYPES = [
        ("general", "General"),
        ("sales", "Ventas"),
        ("purchases", "Compras"),
        ("bank", "Bancos"),
        ("cash", "Caja"),
        ("payroll", "Nóminas"),
        ("closing", "Regularización y cierre"),
        ("other", "Otros"),
    ]

    company = models.ForeignKey(
        "accounts.Company",
        on_delete=models.PROTECT,
        related_name="journals",
    )

    code = models.CharField(max_length=20)
    name = models.CharField(max_length=120)

    journal_type = models.CharField(
        max_length=20,
        choices=JOURNAL_TYPES,
        default="general",
    )

    description = models.TextField(blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "code"],
                name="uq_journal_company_code",
            ),
        ]

        ordering = ["code"]

        verbose_name = "Diario contable"
        verbose_name_plural = "Diarios contables"

    def __str__(self):
        return f"{self.code} - {self.name}"


# ============================================================
# SECUENCIAS CONTABLES
# ============================================================

class AccountingSequence(TimeStampedModel):

    """
    Numeración independiente de asientos por empresa,
    diario y ejercicio contable.
    """

    company = models.ForeignKey(
        "accounts.Company",
        on_delete=models.PROTECT,
        related_name="accounting_sequences",
    )

    journal = models.ForeignKey(
        Journal,
        on_delete=models.PROTECT,
        related_name="sequences",
    )

    year = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1)],
    )

    prefix = models.CharField(max_length=30, blank=True)

    next_number = models.PositiveBigIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
    )

    padding = models.PositiveSmallIntegerField(
        default=6,
        validators=[MinValueValidator(1)],
    )

    active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "journal", "year"],
                name="uq_accounting_sequence_company_journal_year",
            ),
        ]

        ordering = ["company_id", "journal__code", "year"]

        verbose_name = "Secuencia contable"
        verbose_name_plural = "Secuencias contables"

    def __str__(self):
        return (
            f"{self.company.name} - "
            f"{self.journal.code} - {self.year}"
        )


# ============================================================
# ASIENTOS CONTABLES
# ============================================================

class JournalEntry(TimeStampedModel):

    company = models.ForeignKey(
        "accounts.Company",
        on_delete=models.PROTECT,
        related_name="journal_entries",
    )

    journal_record = models.ForeignKey(
        Journal,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="entries",
    )

    # Código de diario anterior.
    # Se conserva por compatibilidad histórica.
    journal = models.CharField(
        max_length=20,
        default="GEN",
    )

    number = models.CharField(max_length=40)
    entry_date = models.DateField()
    description = models.CharField(max_length=255)

    source_type = models.CharField(max_length=40, blank=True)

    source_id = models.PositiveBigIntegerField(
        null=True,
        blank=True,
    )

    external_reference = models.CharField(
        max_length=100,
        blank=True,
    )

    total_debit = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
    )

    total_credit = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
    )

    posted = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "number"],
                name="uq_journal_company_number",
            ),

            # Impide contabilizar dos veces el mismo documento
            # dentro de una misma empresa.
            #
            # MariaDB permite múltiples valores NULL en índices
            # únicos, por lo que los asientos manuales siguen
            # pudiendo tener source_id=None.
            models.UniqueConstraint(
                fields=["company", "source_type", "source_id"],
                name="uq_entry_company_source",
            ),

            models.CheckConstraint(
                condition=Q(total_debit__gte=0),
                name="ck_entry_debit_nonnegative",
            ),

            models.CheckConstraint(
                condition=Q(total_credit__gte=0),
                name="ck_entry_credit_nonnegative",
            ),
        ]

        ordering = ["-entry_date", "-id"]

        verbose_name = "Asiento contable"
        verbose_name_plural = "Asientos contables"

    def __str__(self):
        return f"{self.number} - {self.description}"


# ============================================================
# LÍNEAS DE ASIENTOS
# ============================================================


class JournalLine(TimeStampedModel):

    entry = models.ForeignKey(
        JournalEntry,
        on_delete=models.PROTECT,
        related_name="lines",
    )

    account = models.ForeignKey(
        Account,
        on_delete=models.PROTECT,
        related_name="journal_lines",
    )

    # Cliente o proveedor asociado al apunte contable.
    # Se utiliza, entre otros casos, para identificar
    # la deuda de una factura o el pago de un cliente.
    contact = models.ForeignKey(
        "contacts.Contact",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="journal_lines",
        verbose_name="Cliente / proveedor",
    )

    description = models.CharField(
        max_length=255,
        blank=True,
    )

    debit = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )

    credit = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )

    position = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(debit__gte=0),
                name="ck_line_debit_nonnegative",
            ),

            models.CheckConstraint(
                condition=Q(credit__gte=0),
                name="ck_line_credit_nonnegative",
            ),

            models.CheckConstraint(
                condition=~(
                    Q(debit__gt=0) &
                    Q(credit__gt=0)
                ),
                name="ck_line_one_side_only",
            ),
        ]

        ordering = ["position", "id"]

        verbose_name = "Línea de asiento"
        verbose_name_plural = "Líneas de asiento"

    def __str__(self):
        return f"{self.account.code} - {self.description}"


# ============================================================
# CATÁLOGO MAESTRO DE PLANES CONTABLES
# ============================================================

class ChartOfAccounts(TimeStampedModel):

    code = models.CharField(
        max_length=40,
        unique=True,
    )

    name = models.CharField(max_length=180)

    country = models.CharField(
        max_length=2,
        default="ES",
    )

    version = models.CharField(max_length=30)

    description = models.TextField(blank=True)

    is_default = models.BooleanField(default=False)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["country", "name"]

        verbose_name = "Plan contable"
        verbose_name_plural = "Planes contables"

    def __str__(self):
        return f"{self.name} ({self.version})"


# ============================================================
# CUENTAS MAESTRAS DE LOS PLANES CONTABLES
# ============================================================

class ChartOfAccountsAccount(TimeStampedModel):

    ACCOUNT_TYPES = [
        ("asset", "Activo"),
        ("liability", "Pasivo"),
        ("equity", "Patrimonio neto"),
        ("income", "Ingresos"),
        ("expense", "Gastos"),
        ("other", "Otros"),
    ]

    NORMAL_BALANCES = [
        ("debit", "Deudor"),
        ("credit", "Acreedor"),
        ("variable", "Variable"),
    ]

    chart = models.ForeignKey(
        ChartOfAccounts,
        on_delete=models.PROTECT,
        related_name="accounts",
    )

    parent = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="children",
    )

    code = models.CharField(max_length=20)
    name = models.CharField(max_length=180)
    description = models.TextField(blank=True)

    account_type = models.CharField(
        max_length=20,
        choices=ACCOUNT_TYPES,
        default="other",
    )

    normal_balance = models.CharField(
        max_length=10,
        choices=NORMAL_BALANCES,
        default="variable",
    )

    is_group = models.BooleanField(default=False)
    active = models.BooleanField(default=True)

    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["chart", "code"],
                name="uq_chart_account_code",
            ),
        ]

        ordering = ["sort_order", "code"]

        verbose_name = "Cuenta maestra del plan"
        verbose_name_plural = "Cuentas maestras del plan"

    def __str__(self):
        return f"{self.code} - {self.name}"
