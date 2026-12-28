
from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError
from django.forms import BaseFormSet, formset_factory
from django.utils import timezone

from apps.core.forms import BootstrapFormMixin

from .models import Account, Journal


class JournalEntryForm(BootstrapFormMixin, forms.Form):
    """
    Cabecera de un asiento contable manual.
    Los diarios disponibles pertenecen a la empresa activa.
    """

    journal = forms.ModelChoiceField(
        queryset=Journal.objects.none(),
        label="Diario",
        empty_label="Selecciona un diario",
    )

    entry_date = forms.DateField(
        label="Fecha del asiento",
        initial=timezone.localdate,
        widget=forms.DateInput(
            attrs={"type": "date"},
            format="%Y-%m-%d",
        ),
        input_formats=["%Y-%m-%d"],
    )

    description = forms.CharField(
        label="Descripción",
        max_length=255,
        widget=forms.TextInput(
            attrs={"placeholder": "Descripción del asiento"}
        ),
    )

    external_reference = forms.CharField(
        label="Referencia externa",
        max_length=100,
        required=False,
        widget=forms.TextInput(
            attrs={"placeholder": "Referencia opcional"}
        ),
    )

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)

        self.company = company

        self.fields["journal"].queryset = (
            Journal.objects.filter(
                company=company,
                active=True,
            ).order_by("code")
            if company is not None
            else Journal.objects.none()
        )


class JournalLineForm(BootstrapFormMixin, forms.Form):
    """
    Una línea de un asiento manual.
    """

    account = forms.ModelChoiceField(
        queryset=Account.objects.none(),
        label="Cuenta",
        empty_label="Selecciona una cuenta",
        required=False,
    )

    description = forms.CharField(
        label="Concepto",
        max_length=255,
        required=False,
        widget=forms.TextInput(
            attrs={"placeholder": "Concepto del apunte"}
        ),
    )

    debit = forms.DecimalField(
        label="Debe",
        max_digits=14,
        decimal_places=2,
        required=False,
        initial=Decimal("0.00"),
        min_value=Decimal("0.00"),
        widget=forms.NumberInput(
            attrs={"min": "0", "step": "0.01"}
        ),
    )

    credit = forms.DecimalField(
        label="Haber",
        max_digits=14,
        decimal_places=2,
        required=False,
        initial=Decimal("0.00"),
        min_value=Decimal("0.00"),
        widget=forms.NumberInput(
            attrs={"min": "0", "step": "0.01"}
        ),
    )

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)

        self.company = company

        self.fields["account"].queryset = (
            Account.objects.filter(
                company=company,
                active=True,
                is_group=False,
            ).order_by("code")
            if company is not None
            else Account.objects.none()
        )

    def clean(self):
        cleaned_data = super().clean()

        account = cleaned_data.get("account")
        debit = cleaned_data.get("debit") or Decimal("0.00")
        credit = cleaned_data.get("credit") or Decimal("0.00")

        # Una fila completamente vacía se ignora.
        if account is None:
            if debit != 0 or credit != 0:
                raise ValidationError(
                    "Selecciona una cuenta para el apunte."
                )

            return cleaned_data

        if debit == 0 and credit == 0:
            raise ValidationError(
                "El apunte debe tener un importe en el Debe o en el Haber."
            )

        if debit > 0 and credit > 0:
            raise ValidationError(
                "Un apunte no puede tener importe simultáneamente "
                "en el Debe y en el Haber."
            )

        return cleaned_data


class BaseJournalLineFormSet(BaseFormSet):
    """
    Valida que el asiento tenga al menos dos apuntes completos.
    No exige que esté cuadrado hasta su contabilización.
    """

    def clean(self):
        super().clean()

        if any(self.errors):
            return

        valid_lines = []

        for form in self.forms:
            data = getattr(form, "cleaned_data", None)

            if not data or data.get("DELETE"):
                continue

            account = data.get("account")

            if account is None:
                continue

            valid_lines.append(data)

        if len(valid_lines) < 2:
            raise ValidationError(
                "El asiento debe contener al menos dos apuntes contables."
            )


JournalLineFormSet = formset_factory(
    JournalLineForm,
    formset=BaseJournalLineFormSet,
    extra=2,
    can_delete=True,
    max_num=100,
    validate_max=True,
)
