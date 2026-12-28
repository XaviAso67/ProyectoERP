
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models

from apps.core.models import TimeStampedModel


class Product(TimeStampedModel):

    company = models.ForeignKey(
        "accounts.Company",
        on_delete=models.PROTECT,
        related_name="products",
    )

    # Identificación
    sku = models.CharField(max_length=60)

    # NULL permite varios productos sin código de barras.
    barcode = models.CharField(
        max_length=60,
        null=True,
        blank=True,
    )

    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)

    category = models.CharField(max_length=100, blank=True)
    manufacturer = models.CharField(max_length=120, blank=True)

    # Unidad de medida
    unit = models.CharField(max_length=20, default="ud")

    # Precios y fiscalidad
    purchase_price = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=0,
        validators=[MinValueValidator(0)],
    )

    sale_price = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=0,
        validators=[MinValueValidator(0)],
    )

    purchase_vat_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=21,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )

    sale_vat_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=21,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )

    # Campo conservado por compatibilidad con versiones anteriores.
    vat_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=21,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )

    discount_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )

    # Control de existencias
    manage_stock = models.BooleanField(default=False)

    # Se permiten existencias negativas para reflejar posibles déficits.
    stock = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        default=0,
    )

    minimum_stock = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        default=0,
        validators=[MinValueValidator(0)],
    )

    maximum_stock = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )

    # Información física
    weight = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )

    length = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )

    width = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )

    height = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )

    # Estado
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "sku"],
                name="uq_product_company_sku",
            ),
            models.UniqueConstraint(
                fields=["company", "barcode"],
                name="uq_product_company_barcode",
            ),
        ]
        ordering = ["name"]
        verbose_name = "Producto"
        verbose_name_plural = "Productos"

    def __str__(self):
        return f"{self.sku} - {self.name}"
