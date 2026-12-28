
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models

from apps.core.models import TimeStampedModel


class User(AbstractUser):
    is_general_admin = models.BooleanField(default=False)
    active = models.BooleanField(default=True)

    def __str__(self):
        return self.username


class Company(TimeStampedModel):
    name = models.CharField(max_length=180)

    chart_of_accounts = models.ForeignKey(
        "accounting.ChartOfAccounts",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="companies",
        verbose_name="Plan contable",
    )

    legal_name = models.CharField(max_length=220, blank=True)
    tax_id = models.CharField(max_length=40, blank=True)

    address = models.CharField(max_length=255, blank=True)
    postal_code = models.CharField(max_length=15, blank=True)
    city = models.CharField(max_length=100, blank=True)
    province = models.CharField(max_length=100, blank=True)
    country = models.CharField(max_length=2, default="ES")

    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    website = models.URLField(blank=True)

    logo = models.ImageField(
        upload_to="companies/logos/",
        blank=True,
        null=True,
    )

    currency = models.CharField(max_length=3, default="EUR")
    language = models.CharField(max_length=5, default="es")
    timezone = models.CharField(max_length=50, default="Europe/Madrid")

    fiscal_year_start_month = models.PositiveSmallIntegerField(
        default=1,
        validators=[
            MinValueValidator(1),
            MaxValueValidator(12),
        ],
    )

    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Empresa"
        verbose_name_plural = "Empresas"

    def __str__(self):
        return self.name


class CompanyGroup(TimeStampedModel):
    """
    Grupo de usuarios perteneciente a una empresa.

    Cada empresa administra sus propios grupos.
    Los grupos iniciales del ERP tendrán is_system=True.
    Los grupos creados por la empresa tendrán is_system=False.
    """

    company = models.ForeignKey(
        Company,
        on_delete=models.PROTECT,
        related_name="user_groups",
        verbose_name="Empresa",
    )

    name = models.CharField(
        max_length=100,
        verbose_name="Nombre",
    )

    code = models.SlugField(
        max_length=100,
        verbose_name="Código",
        help_text="Identificador interno único dentro de la empresa.",
    )

    description = models.TextField(
        blank=True,
        verbose_name="Descripción",
    )

    is_system = models.BooleanField(
        default=False,
        verbose_name="Grupo inicial del ERP",
    )

    active = models.BooleanField(
        default=True,
        verbose_name="Activo",
    )

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "name"],
                name="uq_company_group_name",
            ),
            models.UniqueConstraint(
                fields=["company", "code"],
                name="uq_company_group_code",
            ),
        ]
        verbose_name = "Grupo de usuarios"
        verbose_name_plural = "Grupos de usuarios"

    def __str__(self):
        return f"{self.name} - {self.company.name}"


class CompanyGroupPermission(TimeStampedModel):
    """
    Permiso concedido a un grupo de una empresa.

    El catálogo de códigos válidos se definirá centralmente
    en el sistema de permisos del ERP.
    """

    group = models.ForeignKey(
        CompanyGroup,
        on_delete=models.CASCADE,
        related_name="group_permissions",
        verbose_name="Grupo",
    )

    permission_code = models.CharField(
        max_length=100,
        verbose_name="Código del permiso",
        help_text="Ejemplo: sales.create o accounting.post.",
    )

    class Meta:
        ordering = ["permission_code"]
        constraints = [
            models.UniqueConstraint(
                fields=["group", "permission_code"],
                name="uq_company_group_permission",
            )
        ]
        indexes = [
            models.Index(
                fields=["permission_code"],
                name="idx_group_permission_code",
            )
        ]
        verbose_name = "Permiso de grupo"
        verbose_name_plural = "Permisos de grupo"

    def __str__(self):
        return f"{self.group.name} - {self.permission_code}"


class CompanyMembership(TimeStampedModel):
    ROLE_CHOICES = [
        ("admin", "Administrador"),
        ("manager", "Responsable"),
        ("sales", "Comercial"),
        ("purchases", "Compras"),
        ("accounting", "Contabilidad"),
        ("user", "Usuario"),
    ]

    user = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="company_memberships",
    )

    company = models.ForeignKey(
        Company,
        on_delete=models.PROTECT,
        related_name="memberships",
    )

    role = models.CharField(
        max_length=20,
        choices=ROLE_CHOICES,
        default="user",
    )

    active = models.BooleanField(default=True)

    # Se conserva durante la transición al nuevo sistema
    # de permisos basado en grupos.
    permissions = models.JSONField(default=dict, blank=True)

    groups = models.ManyToManyField(
        CompanyGroup,
        through="CompanyMembershipGroup",
        related_name="memberships",
        blank=True,
        verbose_name="Grupos",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "company"],
                name="uq_user_company_membership",
            )
        ]
        ordering = ["company__name"]
        verbose_name = "Membresía de empresa"
        verbose_name_plural = "Membresías de empresa"

    def __str__(self):
        return f"{self.user.username} - {self.company.name}"


class CompanyMembershipGroup(TimeStampedModel):
    """
    Relaciona una membresía con un grupo de la misma empresa.

    Impide asignar a un usuario un grupo perteneciente
    a una empresa diferente.
    """

    membership = models.ForeignKey(
        CompanyMembership,
        on_delete=models.CASCADE,
        related_name="group_assignments",
        verbose_name="Membresía",
    )

    group = models.ForeignKey(
        CompanyGroup,
        on_delete=models.CASCADE,
        related_name="membership_assignments",
        verbose_name="Grupo",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["membership", "group"],
                name="uq_membership_company_group",
            )
        ]
        ordering = ["membership_id", "group__name"]
        verbose_name = "Asignación de grupo"
        verbose_name_plural = "Asignaciones de grupos"

    def clean(self):
        super().clean()

        if (
            self.membership_id
            and self.group_id
            and self.membership.company_id != self.group.company_id
        ):
            raise ValidationError(
                "No puedes asignar a un usuario un grupo "
                "perteneciente a otra empresa."
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return (
            f"{self.membership.user.username} - "
            f"{self.group.name}"
        )


class CompanySetting(TimeStampedModel):
    THEME_CHOICES = [
        ("light", "Claro"),
        ("dark", "Oscuro"),
    ]

    company = models.OneToOneField(
        Company,
        on_delete=models.CASCADE,
        related_name="settings",
    )

    theme = models.CharField(
        max_length=20,
        choices=THEME_CHOICES,
        default="light",
    )

    palette = models.CharField(max_length=40, default="azul")

    primary_color = models.CharField(max_length=7, default="#2563eb")
    primary_hover_color = models.CharField(max_length=7, default="#1d4ed8")

    sidebar_color = models.CharField(max_length=7, default="#172033")
    sidebar_hover_color = models.CharField(max_length=7, default="#263650")

    background_color = models.CharField(max_length=7, default="#f4f6fa")
    surface_color = models.CharField(max_length=7, default="#ffffff")

    text_color = models.CharField(max_length=7, default="#263247")
    muted_color = models.CharField(max_length=7, default="#94a3b8")
    border_color = models.CharField(max_length=7, default="#e8edf3")

    class Meta:
        verbose_name = "Configuración de empresa"
        verbose_name_plural = "Configuraciones de empresa"

    def __str__(self):
        return f"Configuración - {self.company.name}"


class DocumentSequence(TimeStampedModel):
    DOCUMENT_TYPES = [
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
        Company,
        on_delete=models.PROTECT,
        related_name="document_sequences",
    )

    document_type = models.CharField(
        max_length=30,
        choices=DOCUMENT_TYPES,
    )

    prefix = models.CharField(max_length=20, blank=True)

    next_number = models.PositiveBigIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
    )

    padding = models.PositiveSmallIntegerField(
        default=6,
        validators=[MinValueValidator(1)],
    )

    reset_yearly = models.BooleanField(default=False)

    # 0 representa la secuencia general.
    # Los valores positivos representan ejercicios fiscales.
    year = models.PositiveSmallIntegerField(
        default=0,
        validators=[MinValueValidator(0)],
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "document_type", "year"],
                name="uq_company_document_sequence",
            )
        ]

        ordering = ["company_id", "document_type", "year"]

        verbose_name = "Secuencia documental"
        verbose_name_plural = "Secuencias documentales"

    def __str__(self):
        if self.year:
            return (
                f"{self.company.name} - "
                f"{self.get_document_type_display()} - "
                f"{self.year}"
            )

        return (
            f"{self.company.name} - "
            f"{self.get_document_type_display()}"
        )
