
from decimal import Decimal

from django import forms
from django.forms import inlineformset_factory

from apps.core.forms import BootstrapFormMixin
from .models import (
    Contact,
    ContactPerson,
    PaymentTerm,
    PaymentTermLine,
)


class ContactForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Contact

        fields = [
            "code",
            "entity_type",
            "contact_type",
            "name",
            "legal_name",
            "trade_name",
            "business_activity",
            "tax_id",
            "contact_person",
            "email",
            "phone",
            "mobile",
            "fax",
            "website",
            "address",
            "postal_code",
            "city",
            "province",
            "country",
            "billing_address",
            "billing_postal_code",
            "billing_city",
            "billing_province",
            "billing_country",
            "shipping_address",
            "shipping_postal_code",
            "shipping_city",
            "shipping_province",
            "shipping_country",
            "payment_method",
            "payment_term",
            "payment_term_days",
            "credit_limit",
            "discount_percent",
            "bank_name",
            "iban",
            "swift",
            "active",
            "notes",
        ]

        labels = {
            "code": "Código",
            "entity_type": "Tipo de entidad",
            "contact_type": "Relación comercial",
            "name": "Nombre / denominación",
            "legal_name": "Razón social / nombre legal",
            "trade_name": "Nombre comercial",
            "business_activity": "Actividad empresarial",
            "tax_id": "NIF / CIF",
            "contact_person": "Persona de contacto (anterior)",
            "email": "Correo electrónico",
            "phone": "Teléfono",
            "mobile": "Móvil",
            "fax": "Fax",
            "website": "Página web",
            "address": "Dirección",
            "postal_code": "Código postal",
            "city": "Población",
            "province": "Provincia",
            "country": "País",
            "billing_address": "Dirección de facturación",
            "billing_postal_code": "Código postal de facturación",
            "billing_city": "Población de facturación",
            "billing_province": "Provincia de facturación",
            "billing_country": "País de facturación",
            "shipping_address": "Dirección de envío",
            "shipping_postal_code": "Código postal de envío",
            "shipping_city": "Población de envío",
            "shipping_province": "Provincia de envío",
            "shipping_country": "País de envío",
            "payment_method": "Forma de pago",
            "payment_term": "Condición de pago",
            "payment_term_days": "Plazo de pago (días)",
            "credit_limit": "Límite de crédito",
            "discount_percent": "Descuento habitual (%)",
            "bank_name": "Entidad bancaria",
            "iban": "IBAN",
            "swift": "SWIFT / BIC",
            "active": "Contacto activo",
            "notes": "Observaciones",
        }

        widgets = {
            "code": forms.TextInput(attrs={
                "placeholder": "Ej. CLI000001",
                "maxlength": 40,
            }),
            "entity_type": forms.Select(),
            "contact_type": forms.Select(),
            "name": forms.TextInput(attrs={
                "placeholder": "Nombre de la persona o denominación",
            }),
            "legal_name": forms.TextInput(attrs={
                "placeholder": "Nombre legal o razón social",
            }),
            "trade_name": forms.TextInput(attrs={
                "placeholder": "Nombre comercial (si corresponde)",
            }),
            "business_activity": forms.TextInput(attrs={
                "placeholder": "Actividad profesional o empresarial",
            }),
            "tax_id": forms.TextInput(attrs={
                "placeholder": "NIF / CIF",
            }),
            "email": forms.EmailInput(),
            "website": forms.URLInput(attrs={
                "placeholder": "https://",
            }),
            "country": forms.TextInput(attrs={
                "maxlength": 2,
                "placeholder": "ES",
            }),
            "billing_country": forms.TextInput(attrs={
                "maxlength": 2,
                "placeholder": "ES",
            }),
            "shipping_country": forms.TextInput(attrs={
                "maxlength": 2,
                "placeholder": "ES",
            }),
            "payment_term": forms.Select(),
            "payment_term_days": forms.NumberInput(attrs={
                "min": 0,
            }),
            "credit_limit": forms.NumberInput(attrs={
                "min": 0,
                "step": "0.01",
            }),
            "discount_percent": forms.NumberInput(attrs={
                "min": 0,
                "max": 100,
                "step": "0.01",
            }),
            "active": forms.CheckboxInput(),
            "notes": forms.Textarea(attrs={
                "rows": 4,
                "placeholder": "Observaciones internas...",
            }),
        }

    def __init__(self, *args, company=None, **kwargs):
        self.company = company
        super().__init__(*args, **kwargs)

        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs["class"] = "form-check-input"
            else:
                field.widget.attrs["class"] = "form-control"

        self.fields["payment_term"].queryset = (
            PaymentTerm.objects.filter(
                company=self.company,
                active=True,
            ).order_by("name")
            if self.company and self.company.pk
            else PaymentTerm.objects.none()
        )

        self.fields["payment_term"].required = False
        self.fields["payment_term"].empty_label = (
            "Sin condición de pago específica"
        )

        if not self.instance.pk:
            self.fields["active"].initial = True

    def clean_code(self):
        code = self.cleaned_data["code"].strip().upper()

        if not code:
            raise forms.ValidationError(
                "El código es obligatorio."
            )

        if self.company:
            queryset = Contact.objects.filter(
                company=self.company,
                code__iexact=code,
            )

            if self.instance.pk:
                queryset = queryset.exclude(pk=self.instance.pk)

            if queryset.exists():
                raise forms.ValidationError(
                    "Ya existe un contacto con este código "
                    "en la empresa activa."
                )

        return code

    def clean_tax_id(self):
        return self.cleaned_data.get("tax_id", "").strip().upper()

    def clean_trade_name(self):
        return self.cleaned_data.get("trade_name", "").strip()

    def clean_business_activity(self):
        return self.cleaned_data.get("business_activity", "").strip()

    def clean_country(self):
        return self.cleaned_data.get("country", "ES").strip().upper()

    def clean_billing_country(self):
        return self.cleaned_data.get(
            "billing_country", ""
        ).strip().upper()

    def clean_shipping_country(self):
        return self.cleaned_data.get(
            "shipping_country", ""
        ).strip().upper()


class ContactPersonForm(BootstrapFormMixin, forms.ModelForm):
    functions = forms.CharField(
        label="Funciones comerciales",
        required=False,
        widget=forms.Textarea(attrs={
            "rows": 3,
            "placeholder": (
                "Una función por línea. Ejemplo:\n"
                "Presupuestos\n"
                "Pedidos\n"
                "Facturación"
            ),
        }),
        help_text="Escribe una función por línea.",
    )

    class Meta:
        model = ContactPerson
        fields = [
            "name",
            "position",
            "department",
            "email",
            "phone",
            "mobile",
            "functions",
            "is_primary",
            "active",
            "notes",
        ]

        labels = {
            "name": "Nombre y apellidos",
            "position": "Cargo",
            "department": "Departamento",
            "email": "Correo electrónico",
            "phone": "Teléfono",
            "mobile": "Móvil",
            "is_primary": "Persona de contacto principal",
            "active": "Persona activa",
            "notes": "Observaciones",
        }

        widgets = {
            "name": forms.TextInput(attrs={
                "placeholder": "Nombre y apellidos",
            }),
            "position": forms.TextInput(attrs={
                "placeholder": "Ej. Responsable de compras",
            }),
            "department": forms.TextInput(attrs={
                "placeholder": "Ej. Administración",
            }),
            "email": forms.EmailInput(),
            "phone": forms.TextInput(),
            "mobile": forms.TextInput(),
            "is_primary": forms.CheckboxInput(),
            "active": forms.CheckboxInput(),
            "notes": forms.Textarea(attrs={
                "rows": 3,
                "placeholder": "Observaciones internas...",
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.instance.pk:
            self.fields["functions"].initial = "\n".join(
                self.instance.functions or []
            )
        else:
            self.fields["active"].initial = True

        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs["class"] = "form-check-input"
            else:
                field.widget.attrs["class"] = "form-control"

    def save(self, commit=True):
        person = super().save(commit=False)

        raw_functions = self.cleaned_data.get("functions", "")
        person.functions = [
            line.strip()
            for line in raw_functions.splitlines()
            if line.strip()
        ]

        if commit:
            person.save()
            self.save_m2m()

        return person


class PaymentTermForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = PaymentTerm
        fields = [
            "name",
            "description",
            "active",
        ]
        labels = {
            "name": "Nombre de la condición",
            "description": "Descripción",
            "active": "Condición activa",
        }
        widgets = {
            "name": forms.TextInput(attrs={
                "placeholder": "Ej. 30 / 60 / 90 días",
                "maxlength": 120,
            }),
            "description": forms.Textarea(attrs={
                "rows": 3,
                "placeholder": "Descripción de la condición de pago...",
            }),
            "active": forms.CheckboxInput(),
        }

    def __init__(self, *args, company=None, **kwargs):
        self.company = company
        super().__init__(*args, **kwargs)

        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs["class"] = "form-check-input"
            else:
                field.widget.attrs["class"] = "form-control"

        if not self.instance.pk:
            self.fields["active"].initial = True

    def clean_name(self):
        name = self.cleaned_data["name"].strip()

        queryset = PaymentTerm.objects.filter(
            company=self.company,
            name__iexact=name,
        )

        if self.instance.pk:
            queryset = queryset.exclude(pk=self.instance.pk)

        if queryset.exists():
            raise forms.ValidationError(
                "Ya existe una condición de pago con ese nombre "
                "en la empresa activa."
            )

        return name


class PaymentTermLineForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = PaymentTermLine
        fields = [
            "sequence",
            "calculation_type",
            "days_after",
            "fixed_day",
            "percentage",
            "fixed_amount",
        ]
        labels = {
            "sequence": "Orden",
            "calculation_type": "Cálculo de fecha",
            "days_after": "Días",
            "fixed_day": "Día fijo del mes",
            "percentage": "Porcentaje (%)",
            "fixed_amount": "Importe fijo (€)",
        }
        widgets = {
            "sequence": forms.NumberInput(attrs={
                "min": 1,
                "step": 1,
            }),
            "calculation_type": forms.Select(),
            "days_after": forms.NumberInput(attrs={
                "min": 0,
                "step": 1,
                "placeholder": "Ej. 30",
            }),
            "fixed_day": forms.NumberInput(attrs={
                "min": 1,
                "max": 31,
                "step": 1,
                "placeholder": "Ej. 5",
            }),
            "percentage": forms.NumberInput(attrs={
                "min": "0.01",
                "max": "100",
                "step": "0.01",
                "placeholder": "Ej. 33.33",
            }),
            "fixed_amount": forms.NumberInput(attrs={
                "min": "0.01",
                "step": "0.01",
                "placeholder": "Ej. 150.00",
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for field in self.fields.values():
            field.required = False
            field.widget.attrs["class"] = "form-control"

        self.fields["sequence"].required = False
        self.fields["calculation_type"].required = False

    def clean(self):
        cleaned_data = super().clean()

        if not cleaned_data:
            return cleaned_data

        calculation_type = cleaned_data.get("calculation_type")
        days_after = cleaned_data.get("days_after")
        fixed_day = cleaned_data.get("fixed_day")
        percentage = cleaned_data.get("percentage")
        fixed_amount = cleaned_data.get("fixed_amount")

        has_amount = (
            percentage is not None or fixed_amount is not None
        )

        if not has_amount:
            if not any([
                calculation_type,
                days_after is not None,
                fixed_day is not None,
            ]):
                return cleaned_data

            raise forms.ValidationError(
                "Indica un porcentaje o un importe fijo."
            )

        if percentage is not None and fixed_amount is not None:
            raise forms.ValidationError(
                "Indica un porcentaje o un importe fijo, no ambos."
            )

        if calculation_type in [
            PaymentTermLine.INVOICE_DATE,
            PaymentTermLine.END_OF_MONTH,
        ]:
            if days_after is None:
                self.add_error(
                    "days_after",
                    "Debes indicar los días del vencimiento.",
                )
            if fixed_day is not None:
                self.add_error(
                    "fixed_day",
                    "No debes indicar un día fijo en esta modalidad.",
                )

        elif calculation_type == PaymentTermLine.FIXED_DAY:
            if fixed_day is None:
                self.add_error(
                    "fixed_day",
                    "Debes indicar el día fijo del mes.",
                )
            if days_after is not None:
                self.add_error(
                    "days_after",
                    "No debes indicar días en esta modalidad.",
                )

        if calculation_type and "sequence" not in self.errors:
            if cleaned_data.get("sequence") is None:
                self.add_error(
                    "sequence",
                    "Indica el orden del vencimiento.",
                )

        return cleaned_data


PaymentTermLineFormSet = inlineformset_factory(
    PaymentTerm,
    PaymentTermLine,
    form=PaymentTermLineForm,
    extra=2,
    can_delete=True,
    min_num=1,
    validate_min=True,
)


def validate_payment_term_percentages(formset):
    """
    Comprueba que, cuando todos los vencimientos usan porcentajes,
    la suma sea exactamente el 100 %.
    Los importes fijos se validarán al generar los vencimientos
    de una factura concreta.
    """
    if not formset.is_valid():
        return False

    active_forms = [
        form
        for form in formset.forms
        if form.cleaned_data
        and not form.cleaned_data.get("DELETE", False)
        and (
            form.cleaned_data.get("percentage") is not None
            or form.cleaned_data.get("fixed_amount") is not None
        )
    ]

    if not active_forms:
        formset._non_form_errors = formset.error_class([
            "Debes añadir al menos un vencimiento."
        ])
        return False

    percentages = [
        form.cleaned_data.get("percentage")
        for form in active_forms
    ]

    fixed_amounts = [
        form.cleaned_data.get("fixed_amount")
        for form in active_forms
    ]

    if all(value is not None for value in percentages):
        total = sum(percentages, Decimal("0.00"))

        if total != Decimal("100.00"):
            formset._non_form_errors = formset.error_class([
                f"Los porcentajes deben sumar el 100 %. "
                f"Actualmente suman {total} %."
            ])
            return False

    elif any(value is not None for value in percentages) and any(
        value is not None for value in fixed_amounts
    ):
        formset._non_form_errors = formset.error_class([
            "No mezcles porcentajes e importes fijos en una misma "
            "condición de pago."
        ])
        return False

    return True
