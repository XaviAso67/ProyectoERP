
from django import forms

from apps.core.forms import BootstrapFormMixin

from .models import Product


class ProductForm(BootstrapFormMixin, forms.ModelForm):

    class Meta:
        model = Product

        fields = [
            "sku",
            "barcode",
            "name",
            "description",
            "category",
            "manufacturer",
            "unit",
            "purchase_price",
            "sale_price",
            "purchase_vat_rate",
            "sale_vat_rate",
            "discount_percent",
            "manage_stock",
            "stock",
            "minimum_stock",
            "maximum_stock",
            "weight",
            "length",
            "width",
            "height",
            "active",
        ]

        labels = {
            "sku": "Referencia / SKU",
            "barcode": "Código de barras",
            "name": "Nombre del producto",
            "description": "Descripción",
            "category": "Categoría",
            "manufacturer": "Fabricante",
            "unit": "Unidad de medida",
            "purchase_price": "Precio de compra sin IVA",
            "sale_price": "Precio de venta sin IVA",
            "purchase_vat_rate": "IVA de compra (%)",
            "sale_vat_rate": "IVA de venta (%)",
            "discount_percent": "Descuento habitual (%)",
            "manage_stock": "Controlar existencias",
            "stock": "Existencias actuales",
            "minimum_stock": "Stock mínimo",
            "maximum_stock": "Stock máximo",
            "weight": "Peso",
            "length": "Longitud",
            "width": "Anchura",
            "height": "Altura",
            "active": "Producto activo",
        }

        widgets = {
            "sku": forms.TextInput(attrs={
                "placeholder": "Ej. PROD000001",
                "maxlength": 60,
            }),
            "barcode": forms.TextInput(attrs={
                "placeholder": "Código EAN o equivalente",
                "maxlength": 60,
            }),
            "name": forms.TextInput(attrs={
                "placeholder": "Nombre del producto",
                "maxlength": 200,
            }),
            "description": forms.Textarea(attrs={
                "rows": 3,
                "placeholder": "Descripción y características del producto",
            }),
            "category": forms.TextInput(attrs={
                "placeholder": "Ej. Informática",
            }),
            "manufacturer": forms.TextInput(attrs={
                "placeholder": "Fabricante o marca",
            }),
            "unit": forms.TextInput(attrs={
                "placeholder": "ud",
                "maxlength": 20,
            }),
            "purchase_price": forms.NumberInput(attrs={
                "min": "0",
                "step": "0.0001",
            }),
            "sale_price": forms.NumberInput(attrs={
                "min": "0",
                "step": "0.0001",
            }),
            "purchase_vat_rate": forms.NumberInput(attrs={
                "min": "0",
                "max": "100",
                "step": "0.01",
            }),
            "sale_vat_rate": forms.NumberInput(attrs={
                "min": "0",
                "max": "100",
                "step": "0.01",
            }),
            "discount_percent": forms.NumberInput(attrs={
                "min": "0",
                "max": "100",
                "step": "0.01",
            }),
            "manage_stock": forms.CheckboxInput(),
            "stock": forms.NumberInput(attrs={
                "step": "0.001",
            }),
            "minimum_stock": forms.NumberInput(attrs={
                "min": "0",
                "step": "0.001",
            }),
            "maximum_stock": forms.NumberInput(attrs={
                "min": "0",
                "step": "0.001",
            }),
            "weight": forms.NumberInput(attrs={
                "min": "0",
                "step": "0.001",
            }),
            "length": forms.NumberInput(attrs={
                "min": "0",
                "step": "0.01",
            }),
            "width": forms.NumberInput(attrs={
                "min": "0",
                "step": "0.01",
            }),
            "height": forms.NumberInput(attrs={
                "min": "0",
                "step": "0.01",
            }),
            "active": forms.CheckboxInput(),
        }

    def __init__(self, *args, company=None, **kwargs):
        self.company = company
        super().__init__(*args, **kwargs)

        if not self.instance.pk:
            self.fields["active"].initial = True

        self.field_sections = [
            (
                "Identificación",
                [
                    self["sku"],
                    self["barcode"],
                    self["name"],
                    self["description"],
                    self["category"],
                    self["manufacturer"],
                    self["unit"],
                ],
            ),
            (
                "Precios e impuestos",
                [
                    self["purchase_price"],
                    self["sale_price"],
                    self["purchase_vat_rate"],
                    self["sale_vat_rate"],
                    self["discount_percent"],
                ],
            ),
            (
                "Control de existencias",
                [
                    self["manage_stock"],
                    self["stock"],
                    self["minimum_stock"],
                    self["maximum_stock"],
                ],
            ),
            (
                "Información física",
                [
                    self["weight"],
                    self["length"],
                    self["width"],
                    self["height"],
                ],
            ),
            (
                "Estado",
                [
                    self["active"],
                ],
            ),
        ]

    def clean_sku(self):
        sku = self.cleaned_data["sku"].strip().upper()

        if not sku:
            raise forms.ValidationError(
                "La referencia SKU es obligatoria."
            )

        if self.company:
            queryset = Product.objects.filter(
                company=self.company,
                sku__iexact=sku,
            )

            if self.instance.pk:
                queryset = queryset.exclude(pk=self.instance.pk)

            if queryset.exists():
                raise forms.ValidationError(
                    "Ya existe un producto con esta referencia "
                    "en la empresa activa."
                )

        return sku

    def clean_barcode(self):
        barcode = (self.cleaned_data.get("barcode") or "").strip()

        # Los códigos vacíos se guardan como NULL.
        # MariaDB permite múltiples NULL en una restricción UNIQUE.
        if not barcode:
            return None

        barcode = barcode.upper()

        if self.company:
            queryset = Product.objects.filter(
                company=self.company,
                barcode__iexact=barcode,
            )

            if self.instance.pk:
                queryset = queryset.exclude(pk=self.instance.pk)

            if queryset.exists():
                raise forms.ValidationError(
                    "Ya existe un producto con este código de barras "
                    "en la empresa activa."
                )

        return barcode

    def clean_category(self):
        return self.cleaned_data.get("category", "").strip()

    def clean_manufacturer(self):
        return self.cleaned_data.get("manufacturer", "").strip()

    def clean_unit(self):
        unit = self.cleaned_data.get("unit", "").strip()

        if not unit:
            raise forms.ValidationError(
                "La unidad de medida es obligatoria."
            )

        return unit

    def clean(self):
        cleaned_data = super().clean()

        minimum_stock = cleaned_data.get("minimum_stock")
        maximum_stock = cleaned_data.get("maximum_stock")

        if (
            maximum_stock is not None
            and minimum_stock is not None
            and maximum_stock < minimum_stock
        ):
            self.add_error(
                "maximum_stock",
                "El stock máximo no puede ser inferior al stock mínimo."
            )

        return cleaned_data
