
from django import forms

from apps.core.forms import BootstrapFormMixin
from apps.catalog.models import Product
from apps.contacts.models import Contact, ContactPerson, PaymentTerm

from .models import PurchaseDocument, PurchaseLine


class PurchaseDocumentForm(BootstrapFormMixin, forms.ModelForm):
    """
    Formulario para crear y editar documentos de compra.
    Los proveedores, interlocutores y condiciones de pago
    se limitan a la empresa activa.
    """

    class Meta:
        model = PurchaseDocument
        fields = [
            "document_type",
            "supplier",
            "contact_person",
            "document_date",
            "due_date",
            "external_reference",
            "payment_method",
            "payment_term",
            "payment_term_days",
            "notes",
        ]

        labels = {
            "document_type": "Tipo de documento",
            "supplier": "Proveedor",
            "contact_person": "Interlocutor",
            "document_date": "Fecha del documento",
            "due_date": "Fecha de vencimiento",
            "external_reference": "Referencia del proveedor",
            "payment_method": "Forma de pago",
            "payment_term": "Condición de pago",
            "payment_term_days": "Plazo de pago (días)",
            "notes": "Observaciones",
        }

        widgets = {
            "document_date": forms.DateInput(
                attrs={"type": "date"},
                format="%Y-%m-%d",
            ),
            "due_date": forms.DateInput(
                attrs={"type": "date"},
                format="%Y-%m-%d",
            ),
            "external_reference": forms.TextInput(
                attrs={"placeholder": "Referencia externa"}
            ),
            "payment_term_days": forms.NumberInput(
                attrs={"min": "0"}
            ),
            "notes": forms.Textarea(
                attrs={"rows": 3}
            ),
        }

    def __init__(
        self,
        *args,
        company=None,
        document_type=None,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)

        self.company = company

        self.fields["supplier"].queryset = (
            Contact.objects.filter(
                company=company,
                contact_type__in=[
                    Contact.SUPPLIER,
                    Contact.BOTH,
                ],
                active=True,
            ).order_by("name")
            if company is not None
            else Contact.objects.none()
        )

        self.fields["contact_person"].required = False
        self.fields["contact_person"].queryset = ContactPerson.objects.none()
        self.fields["contact_person"].empty_label = "Sin interlocutor"

        self.fields["payment_term"].required = False
        self.fields["payment_term"].queryset = (
            PaymentTerm.objects.filter(
                company=company,
                active=True,
            ).order_by("name")
            if company is not None
            else PaymentTerm.objects.none()
        )
        self.fields["payment_term"].empty_label = (
            "Usar la condición de pago del proveedor"
        )

        # Obtener el proveedor seleccionado, tanto en formularios
        # enviados como al editar una instancia existente.
        supplier_id = None

        if self.is_bound:
            supplier_id = self.data.get(
                self.add_prefix("supplier")
            )
        elif self.instance and self.instance.supplier_id:
            supplier_id = self.instance.supplier_id

        if company is not None and supplier_id:
            self.fields["contact_person"].queryset = (
                ContactPerson.objects.filter(
                    contact__company=company,
                    contact_id=supplier_id,
                    active=True,
                ).order_by("-is_primary", "name")
            )

        if document_type:
            self.fields["document_type"].initial = document_type
            self.fields["document_type"].disabled = True

        self.fields["supplier"].empty_label = "Selecciona un proveedor"

    def clean(self):
        cleaned_data = super().clean()

        supplier = cleaned_data.get("supplier")
        person = cleaned_data.get("contact_person")
        payment_term = cleaned_data.get("payment_term")

        if person and not supplier:
            self.add_error(
                "contact_person",
                "Selecciona primero un proveedor.",
            )

        elif person and supplier:
            if person.contact_id != supplier.pk:
                self.add_error(
                    "contact_person",
                    "El interlocutor seleccionado no pertenece "
                    "al proveedor indicado.",
                )

            elif not person.active:
                self.add_error(
                    "contact_person",
                    "El interlocutor seleccionado está inactivo.",
                )

            elif self.company and person.contact.company_id != self.company.pk:
                self.add_error(
                    "contact_person",
                    "El interlocutor no pertenece a la empresa activa.",
                )

        if payment_term and self.company:
            if payment_term.company_id != self.company.pk:
                self.add_error(
                    "payment_term",
                    "La condición de pago no pertenece "
                    "a la empresa activa.",
                )

        return cleaned_data


class PurchaseLineForm(BootstrapFormMixin, forms.ModelForm):
    """
    Formulario para las líneas de un documento de compra.
    Los productos se limitan a la empresa activa.
    """

    class Meta:
        model = PurchaseLine
        fields = [
            "product",
            "product_sku",
            "description",
            "unit",
            "quantity",
            "unit_price",
            "discount_percent",
            "vat_rate",
        ]

        labels = {
            "product": "Producto del catálogo",
            "product_sku": "Referencia del proveedor",
            "description": "Descripción",
            "unit": "Unidad",
            "quantity": "Cantidad",
            "unit_price": "Precio unitario",
            "discount_percent": "Descuento (%)",
            "vat_rate": "IVA (%)",
        }

        widgets = {
            "product_sku": forms.TextInput(
                attrs={"placeholder": "Referencia"}
            ),
            "description": forms.TextInput(
                attrs={"placeholder": "Descripción del artículo"}
            ),
            "quantity": forms.NumberInput(
                attrs={"min": "0.0001", "step": "0.0001"}
            ),
            "unit_price": forms.NumberInput(
                attrs={"min": "0", "step": "0.0001"}
            ),
            "discount_percent": forms.NumberInput(
                attrs={"min": "0", "max": "100", "step": "0.01"}
            ),
            "vat_rate": forms.NumberInput(
                attrs={"min": "0", "max": "100", "step": "0.01"}
            ),
        }

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)

        self.company = company

        self.fields["product"].queryset = (
            Product.objects.filter(
                company=company,
                active=True,
            ).order_by("name")
            if company is not None
            else Product.objects.none()
        )

        self.fields["product"].required = False
        self.fields["product"].empty_label = (
            "Artículo libre / sin catálogo"
        )


class PurchaseConversionForm(BootstrapFormMixin, forms.Form):
    """
    Formulario general para convertir un documento de compra.
    """

    document_date = forms.DateField(
        label="Fecha del nuevo documento",
        required=True,
        widget=forms.DateInput(
            attrs={"type": "date"},
            format="%Y-%m-%d",
        ),
        input_formats=["%Y-%m-%d"],
    )


class PurchaseConversionLineForm(BootstrapFormMixin, forms.Form):
    """
    Selección de una línea de origen y cantidad que se desea convertir.

    El queryset de source_line debe limitarse en la vista a las líneas
    del documento de origen.
    """

    source_line = forms.ModelChoiceField(
        label="Línea de origen",
        queryset=PurchaseLine.objects.none(),
        widget=forms.HiddenInput(),
    )

    quantity = forms.DecimalField(
        label="Cantidad a convertir",
        required=False,
        max_digits=14,
        decimal_places=3,
        min_value=0,
        widget=forms.NumberInput(
            attrs={
                "class": "form-control",
                "min": "0",
                "step": "0.001",
            }
        ),
    )

    def __init__(self, *args, source_lines=None, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["source_line"].queryset = (
            source_lines
            if source_lines is not None
            else PurchaseLine.objects.none()
        )
