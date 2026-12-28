
from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError

from apps.core.forms import BootstrapFormMixin
from apps.accounting.models import Account, Journal
from apps.contacts.models import Contact
from apps.sales.models import SalesDueDate
from apps.purchases.models import PurchaseDueDate

from .models import (
    BankAccount,
    CashRegister,
    SalesPayment,
    PurchasePayment,
)


class TreasuryBaseForm(BootstrapFormMixin, forms.ModelForm):
    """
    Formulario base de Tesorería.
    Restringe las relaciones contables a la empresa activa.
    """

    def __init__(self, *args, **kwargs):
        self.company = kwargs.pop("company", None)

        if self.company is None or not self.company.pk:
            raise ValueError(
                "Es obligatorio indicar la empresa activa "
                "para utilizar este formulario."
            )

        super().__init__(*args, **kwargs)

        if (
            self.instance.pk
            and self.instance.company_id != self.company.pk
        ):
            raise ValueError(
                "El objeto de Tesorería no pertenece "
                "a la empresa activa."
            )

        if not self.instance.pk:
            self.instance.company = self.company

        if "accounting_account" in self.fields:
            self.fields["accounting_account"].queryset = (
                Account.objects.filter(
                    company=self.company,
                    active=True,
                    is_group=False,
                    account_type="asset",
                ).order_by("code")
            )

            self.fields["accounting_account"].empty_label = (
                "Selecciona una cuenta contable"
            )


class BankAccountForm(TreasuryBaseForm):

    class Meta:
        model = BankAccount
        fields = [
            "name",
            "bank_name",
            "account_holder",
            "iban",
            "bic",
            "currency",
            "accounting_account",
            "journal",
            "is_default_for_receipts",
            "is_default_for_payments",
            "active",
            "notes",
        ]
        labels = {
            "name": "Nombre de la cuenta",
            "bank_name": "Entidad bancaria",
            "account_holder": "Titular de la cuenta",
            "iban": "IBAN",
            "bic": "BIC / SWIFT",
            "currency": "Moneda",
            "accounting_account": "Cuenta contable asociada",
            "journal": "Diario contable",
            "is_default_for_receipts": "Cuenta predeterminada para cobros",
            "is_default_for_payments": "Cuenta predeterminada para pagos",
            "active": "Cuenta activa",
            "notes": "Observaciones",
        }
        widgets = {
            "name": forms.TextInput(attrs={
                "placeholder": "Cuenta principal",
            }),
            "bank_name": forms.TextInput(attrs={
                "placeholder": "Nombre del banco",
            }),
            "account_holder": forms.TextInput(attrs={
                "placeholder": "Titular de la cuenta",
            }),
            "iban": forms.TextInput(attrs={
                "placeholder": "ES00 0000 0000 0000 0000 0000",
                "autocomplete": "off",
            }),
            "bic": forms.TextInput(attrs={
                "placeholder": "Código BIC / SWIFT",
            }),
            "currency": forms.TextInput(attrs={
                "placeholder": "EUR",
                "maxlength": "3",
            }),
            "journal": forms.Select(),
            "notes": forms.Textarea(attrs={
                "rows": 3,
                "placeholder": "Observaciones adicionales",
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["journal"].queryset = (
            Journal.objects.filter(
                company=self.company,
                active=True,
                journal_type="bank",
            ).order_by("code")
        )
        self.fields["journal"].empty_label = (
            "Selecciona el diario de bancos"
        )


class CashRegisterForm(TreasuryBaseForm):

    class Meta:
        model = CashRegister
        fields = [
            "name",
            "location",
            "currency",
            "accounting_account",
            "journal",
            "is_default_for_receipts",
            "is_default_for_payments",
            "active",
            "notes",
        ]
        labels = {
            "name": "Nombre de la caja",
            "location": "Ubicación",
            "currency": "Moneda",
            "accounting_account": "Cuenta contable asociada",
            "journal": "Diario contable",
            "is_default_for_receipts": "Caja predeterminada para cobros",
            "is_default_for_payments": "Caja predeterminada para pagos",
            "active": "Caja activa",
            "notes": "Observaciones",
        }
        widgets = {
            "name": forms.TextInput(attrs={
                "placeholder": "Caja principal",
            }),
            "location": forms.TextInput(attrs={
                "placeholder": "Recepción, tienda, oficina...",
            }),
            "currency": forms.TextInput(attrs={
                "placeholder": "EUR",
                "maxlength": "3",
            }),
            "journal": forms.Select(),
            "notes": forms.Textarea(attrs={
                "rows": 3,
                "placeholder": "Observaciones adicionales",
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["journal"].queryset = (
            Journal.objects.filter(
                company=self.company,
                active=True,
                journal_type="cash",
            ).order_by("code")
        )
        self.fields["journal"].empty_label = (
            "Selecciona el diario de caja"
        )


class SalesPaymentForm(BootstrapFormMixin, forms.ModelForm):
    """
    Alta de cobros de clientes.
    Solo permite seleccionar elementos de la empresa activa.
    """

    class Meta:
        model = SalesPayment
        fields = [
            "customer",
            "payment_date",
            "amount",
            "payment_method",
            "bank_account",
            "cash_register",
            "reference",
            "notes",
        ]
        labels = {
            "customer": "Cliente",
            "payment_date": "Fecha del cobro",
            "amount": "Importe",
            "payment_method": "Forma de cobro",
            "bank_account": "Cuenta bancaria",
            "cash_register": "Caja",
            "reference": "Referencia",
            "notes": "Observaciones",
        }
        widgets = {
            "customer": forms.Select(),
            "payment_date": forms.DateInput(attrs={
                "type": "date",
            }),
            "amount": forms.NumberInput(attrs={
                "min": "0.01",
                "step": "0.01",
                "placeholder": "0,00",
            }),
            "payment_method": forms.Select(),
            "bank_account": forms.Select(),
            "cash_register": forms.Select(),
            "reference": forms.TextInput(attrs={
                "placeholder": "Referencia bancaria o justificante",
            }),
            "notes": forms.Textarea(attrs={
                "rows": 3,
                "placeholder": "Observaciones del cobro",
            }),
        }

    def __init__(self, *args, **kwargs):
        self.company = kwargs.pop("company", None)

        if self.company is None or not self.company.pk:
            raise ValueError(
                "Es obligatorio indicar la empresa activa."
            )

        super().__init__(*args, **kwargs)

        if (
            self.instance.pk
            and self.instance.company_id != self.company.pk
        ):
            raise ValidationError(
                "El cobro pertenece a otra empresa."
            )

        if not self.instance.pk:
            self.instance.company = self.company

        self.fields["customer"].queryset = (
            Contact.objects.filter(
                company=self.company,
                contact_type__in=[
                    Contact.CUSTOMER,
                    Contact.BOTH,
                ],
                active=True,
            ).order_by("name")
        )

        self.fields["bank_account"].queryset = (
            BankAccount.objects.filter(
                company=self.company,
                active=True,
            ).order_by("name")
        )

        self.fields["cash_register"].queryset = (
            CashRegister.objects.filter(
                company=self.company,
                active=True,
            ).order_by("name")
        )

        self.fields["bank_account"].required = False
        self.fields["cash_register"].required = False


class SalesPaymentAllocationForm(BootstrapFormMixin, forms.Form):
    """
    Aplica una parte de un cobro a un vencimiento de venta.
    """

    due_date = forms.ModelChoiceField(
        queryset=SalesDueDate.objects.none(),
        label="Factura y vencimiento",
        empty_label="Selecciona un vencimiento",
    )

    amount = forms.DecimalField(
        label="Importe a aplicar",
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0.01"),
        widget=forms.NumberInput(attrs={
            "min": "0.01",
            "step": "0.01",
            "placeholder": "0,00",
        }),
    )

    def __init__(self, *args, **kwargs):
        self.payment = kwargs.pop("payment", None)
        due_dates = kwargs.pop("due_dates", None)

        if self.payment is None or not self.payment.pk:
            raise ValueError(
                "Es obligatorio indicar un cobro válido."
            )

        super().__init__(*args, **kwargs)

        due_date_ids = [
            due_date.pk
            for due_date in (due_dates or [])
            if due_date.pk
        ]

        self.fields["due_date"].queryset = (
            SalesDueDate.objects.filter(
                pk__in=due_date_ids,
                company=self.payment.company,
                invoice__customer=self.payment.customer,
                invoice__status="posted",
            ).select_related(
                "invoice",
            ).order_by(
                "due_date",
                "installment_number",
            )
        )

        self.fields["due_date"].label_from_instance = (
            self._format_due_date
        )

    @staticmethod
    def _format_due_date(due_date):
        return (
            f"{due_date.invoice.number} · "
            f"Vencimiento {due_date.installment_number} · "
            f"{due_date.due_date:%d/%m/%Y} · "
            f"Importe {due_date.amount:.2f} € · "
            f"Pendiente {due_date.pending_amount:.2f} €"
        )

    def clean(self):
        cleaned_data = super().clean()

        due_date = cleaned_data.get("due_date")
        amount = cleaned_data.get("amount")

        if due_date:
            if due_date.company_id != self.payment.company_id:
                self.add_error(
                    "due_date",
                    "El vencimiento no pertenece a la empresa del cobro.",
                )

            elif due_date.invoice.customer_id != self.payment.customer_id:
                self.add_error(
                    "due_date",
                    "La factura no pertenece al cliente del cobro.",
                )

            elif due_date.invoice.status != "posted":
                self.add_error(
                    "due_date",
                    "Solo se pueden aplicar cobros a facturas contabilizadas.",
                )

        if amount is not None:
            if amount > self.payment.unallocated_amount:
                self.add_error(
                    "amount",
                    "El importe supera el saldo disponible del cobro.",
                )

            if (
                due_date
                and amount > due_date.pending_amount
            ):
                self.add_error(
                    "amount",
                    "El importe supera el pendiente del vencimiento.",
                )

        return cleaned_data


class PurchasePaymentForm(BootstrapFormMixin, forms.ModelForm):
    """
    Alta de pagos a proveedores.
    Solo permite seleccionar elementos de la empresa activa.
    """

    class Meta:
        model = PurchasePayment
        fields = [
            "supplier",
            "payment_date",
            "amount",
            "payment_method",
            "bank_account",
            "cash_register",
            "reference",
            "notes",
        ]
        labels = {
            "supplier": "Proveedor",
            "payment_date": "Fecha del pago",
            "amount": "Importe",
            "payment_method": "Forma de pago",
            "bank_account": "Cuenta bancaria",
            "cash_register": "Caja",
            "reference": "Referencia",
            "notes": "Observaciones",
        }
        widgets = {
            "supplier": forms.Select(),
            "payment_date": forms.DateInput(attrs={
                "type": "date",
            }),
            "amount": forms.NumberInput(attrs={
                "min": "0.01",
                "step": "0.01",
                "placeholder": "0,00",
            }),
            "payment_method": forms.Select(),
            "bank_account": forms.Select(),
            "cash_register": forms.Select(),
            "reference": forms.TextInput(attrs={
                "placeholder": "Referencia bancaria o justificante",
            }),
            "notes": forms.Textarea(attrs={
                "rows": 3,
                "placeholder": "Observaciones del pago",
            }),
        }

    def __init__(self, *args, **kwargs):
        self.company = kwargs.pop("company", None)

        if self.company is None or not self.company.pk:
            raise ValueError(
                "Es obligatorio indicar la empresa activa."
            )

        super().__init__(*args, **kwargs)

        if (
            self.instance.pk
            and self.instance.company_id != self.company.pk
        ):
            raise ValidationError(
                "El pago pertenece a otra empresa."
            )

        if not self.instance.pk:
            self.instance.company = self.company

        self.fields["supplier"].queryset = (
            Contact.objects.filter(
                company=self.company,
                contact_type__in=[
                    Contact.SUPPLIER,
                    Contact.BOTH,
                ],
                active=True,
            ).order_by("name")
        )

        self.fields["bank_account"].queryset = (
            BankAccount.objects.filter(
                company=self.company,
                active=True,
            ).order_by("name")
        )

        self.fields["cash_register"].queryset = (
            CashRegister.objects.filter(
                company=self.company,
                active=True,
            ).order_by("name")
        )

        self.fields["bank_account"].required = False
        self.fields["cash_register"].required = False


class PurchasePaymentAllocationForm(BootstrapFormMixin, forms.Form):
    """
    Aplica una parte de un pago a un vencimiento de compra.
    """

    due_date = forms.ModelChoiceField(
        queryset=PurchaseDueDate.objects.none(),
        label="Factura y vencimiento",
        empty_label="Selecciona un vencimiento",
    )

    amount = forms.DecimalField(
        label="Importe a aplicar",
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0.01"),
        widget=forms.NumberInput(attrs={
            "min": "0.01",
            "step": "0.01",
            "placeholder": "0,00",
        }),
    )

    def __init__(self, *args, **kwargs):
        self.payment = kwargs.pop("payment", None)
        due_dates = kwargs.pop("due_dates", None)

        if self.payment is None or not self.payment.pk:
            raise ValueError(
                "Es obligatorio indicar un pago válido."
            )

        super().__init__(*args, **kwargs)

        due_date_ids = [
            due_date.pk
            for due_date in (due_dates or [])
            if due_date.pk
        ]

        self.fields["due_date"].queryset = (
            PurchaseDueDate.objects.filter(
                pk__in=due_date_ids,
                company=self.payment.company,
                invoice__supplier=self.payment.supplier,
                invoice__status="posted",
                invoice__document_type="bill",
            ).select_related(
                "invoice",
            ).order_by(
                "due_date",
                "installment_number",
            )
        )

        self.fields["due_date"].label_from_instance = (
            self._format_due_date
        )

    @staticmethod
    def _format_due_date(due_date):
        return (
            f"{due_date.invoice.number} · "
            f"Vencimiento {due_date.installment_number} · "
            f"{due_date.due_date:%d/%m/%Y} · "
            f"Importe {due_date.amount:.2f} € · "
            f"Pendiente {due_date.pending_amount:.2f} €"
        )

    def clean(self):
        cleaned_data = super().clean()

        due_date = cleaned_data.get("due_date")
        amount = cleaned_data.get("amount")

        if due_date:
            if due_date.company_id != self.payment.company_id:
                self.add_error(
                    "due_date",
                    "El vencimiento no pertenece a la empresa del pago.",
                )

            elif due_date.invoice.supplier_id != self.payment.supplier_id:
                self.add_error(
                    "due_date",
                    "La factura no pertenece al proveedor del pago.",
                )

            elif (
                due_date.invoice.document_type != "bill"
                or due_date.invoice.status != "posted"
            ):
                self.add_error(
                    "due_date",
                    "Solo se pueden pagar facturas de compra contabilizadas.",
                )

        if amount is not None:
            if amount > self.payment.unallocated_amount:
                self.add_error(
                    "amount",
                    "El importe supera el saldo disponible del pago.",
                )

            if (
                due_date
                and amount > due_date.pending_amount
            ):
                self.add_error(
                    "amount",
                    "El importe supera el pendiente del vencimiento.",
                )

        return cleaned_data
