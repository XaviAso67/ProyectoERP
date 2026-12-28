
from datetime import date

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.accounts.models import Company
from apps.accounting.models import Account, Journal

from apps.treasury.models import (
    BankAccount,
    CashRegister,
    validate_iban_checksum,
)


class TreasuryModelTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.company = Company.objects.create(
            name="Empresa Tesorería Test",
            currency="EUR",
        )

        cls.account_bank = Account.objects.create(
            company=cls.company,
            code="572000",
            name="Bancos e instituciones de crédito",
            account_type="asset",
            normal_balance="debit",
            is_group=False,
            active=True,
        )

        cls.account_cash = Account.objects.create(
            company=cls.company,
            code="570000",
            name="Caja",
            account_type="asset",
            normal_balance="debit",
            is_group=False,
            active=True,
        )

        cls.journal_bank = Journal.objects.create(
            company=cls.company,
            code="BAN",
            name="Diario de bancos",
            journal_type="bank",
            active=True,
        )

        cls.journal_cash = Journal.objects.create(
            company=cls.company,
            code="CAJ",
            name="Diario de caja",
            journal_type="cash",
            active=True,
        )

    def test_valid_iban_checksum(self):
        validate_iban_checksum("ES9121000418450200051332")

    def test_invalid_iban_checksum(self):
        with self.assertRaises(ValidationError):
            validate_iban_checksum("ES0021000418450200051332")

    def test_bank_account_normalizes_iban(self):
        account = BankAccount(
            company=self.company,
            name="Cuenta principal",
            iban="es91 2100 0418 4502 0005 1332",
            currency="eur",
            accounting_account=self.account_bank,
            journal=self.journal_bank,
        )

        account.full_clean()

        self.assertEqual(
            account.iban,
            "ES9121000418450200051332",
        )

        self.assertEqual(account.currency, "EUR")

    def test_bank_account_rejects_wrong_journal_type(self):
        account = BankAccount(
            company=self.company,
            name="Cuenta incorrecta",
            accounting_account=self.account_bank,
            journal=self.journal_cash,
        )

        with self.assertRaises(ValidationError):
            account.full_clean()

    def test_cash_register_rejects_wrong_journal_type(self):
        cash = CashRegister(
            company=self.company,
            name="Caja incorrecta",
            accounting_account=self.account_cash,
            journal=self.journal_bank,
        )

        with self.assertRaises(ValidationError):
            cash.full_clean()

    def test_bank_account_rejects_inactive_default(self):
        account = BankAccount(
            company=self.company,
            name="Cuenta inactiva",
            accounting_account=self.account_bank,
            journal=self.journal_bank,
            active=False,
            is_default_for_receipts=True,
        )

        with self.assertRaises(ValidationError):
            account.full_clean()

    def test_cash_register_rejects_inactive_default(self):
        cash = CashRegister(
            company=self.company,
            name="Caja inactiva",
            accounting_account=self.account_cash,
            journal=self.journal_cash,
            active=False,
            is_default_for_receipts=True,
        )

        with self.assertRaises(ValidationError):
            cash.full_clean()

    def test_duplicate_default_bank_account_is_rejected(self):
        BankAccount.objects.create(
            company=self.company,
            name="Cuenta principal",
            accounting_account=self.account_bank,
            journal=self.journal_bank,
            is_default_for_receipts=True,
        )

        duplicate = BankAccount(
            company=self.company,
            name="Cuenta secundaria",
            accounting_account=self.account_bank,
            journal=self.journal_bank,
            is_default_for_receipts=True,
        )

        with self.assertRaises(ValidationError):
            duplicate.full_clean()

    def test_duplicate_default_cash_register_is_rejected(self):
        CashRegister.objects.create(
            company=self.company,
            name="Caja principal",
            accounting_account=self.account_cash,
            journal=self.journal_cash,
            is_default_for_receipts=True,
        )

        duplicate = CashRegister(
            company=self.company,
            name="Caja secundaria",
            accounting_account=self.account_cash,
            journal=self.journal_cash,
            is_default_for_receipts=True,
        )

        with self.assertRaises(ValidationError):
            duplicate.full_clean()
