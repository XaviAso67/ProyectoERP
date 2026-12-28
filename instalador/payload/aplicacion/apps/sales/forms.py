from django import forms

from apps.core.forms import BootstrapFormMixin
from apps.catalog.models import Product
from apps.contacts.models import Contact, ContactPerson

from .models import SalesDocument, SalesLine


class SalesDocumentForm(BootstrapFormMixin, forms.ModelForm):
    """
    Formulario para crear documentos de venta.
    Los clientes y sus interlocutores se limitan a la empresa activa.
    """

    class Meta:
        model = SalesDocument
        fields = [
            "document_type",
            "customer",
            "contact_person",
            "document_date",
            "due_date",
            "external_reference",
            "notes",
        ]

        labels = {
            "document_type": "Tipo de documento",
            "customer": "Cliente",
            "contact_person": "Interlocutor",
            "document_date": "Fecha del documento",
            "due_date": "Fecha de vencimiento",
            "external_reference": "Referencia externa",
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

        self.fields["customer"].queryset = (
            Contact.objects.filter(
                company=company,
                contact_type__in=[
                    Contact.CUSTOMER,
                    Contact.BOTH,
                ],
                active=True,
            ).order_by("name")
            if company is not None
            else Contact.objects.none()
        )

        self.fields["contact_person"].required = False
        self.fields["contact_person"].queryset = ContactPerson.objects.none()
        self.fields["contact_person"].empty_label = (
            "Sin interlocutor"
        )

        # Obtener el cliente seleccionado, tanto en formularios
        # enviados como al editar una instancia existente.
        customer_id = None

        if self.is_bound:
            customer_id = self.data.get(
                self.add_prefix("customer")
            )
        elif self.instance and self.instance.customer_id:
            customer_id = self.instance.customer_id

        if company is not None and customer_id:
            self.fields["contact_person"].queryset = (
                ContactPerson.objects.filter(
                    contact__company=company,
                    contact_id=customer_id,
                    active=True,
                ).order_by("-is_primary", "name")
            )

        if document_type:
            self.fields["document_type"].initial = document_type
            self.fields["document_type"].disabled = True

        self.fields["customer"].empty_label = "Selecciona un cliente"

    def clean(self):
        cleaned_data = super().clean()

        customer = cleaned_data.get("customer")
        person = cleaned_data.get("contact_person")

        if person and not customer:
            self.add_error(
                "contact_person",
                "Selecciona primero un cliente.",
            )

        elif person and customer:
            if person.contact_id != customer.pk:
                self.add_error(
                    "contact_person",
                    "El interlocutor seleccionado no pertenece "
                    "al cliente indicado.",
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

        return cleaned_data


class SalesLineForm(BootstrapFormMixin, forms.ModelForm):
    """
    Formulario para las líneas de un documento de venta.
    Los productos se limitan a la empresa activa.
    """

    class Meta:
        model = SalesLine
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
            "product_sku": "Referencia",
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
                attrs={"min": "0.001", "step": "0.001"}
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
