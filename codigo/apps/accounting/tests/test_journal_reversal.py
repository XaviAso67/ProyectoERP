
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.accounts.models import Company
from apps.accounting.models import Account, Journal, JournalEntry
from apps.accounting.services import (
    create_journal_entry,
    post_journal_entry,
    reverse_journal_entry,
)


class JournalReversalTests(TestCase):

    def setUp(self):
        self.company = Company.objects.create(
            name="Empresa pruebas reversión",
        )

        self.journal = Journal.objects.create(
            company=self.company,
            code="GEN",
            name="Diario general",
            journal_type="general",
            active=True,
        )

        self.account_debit = self.create_account(
            "4300",
            "Clientes",
            "asset",
            "debit",
        )

        self.account_credit = self.create_account(
            "700",
            "Ventas",
            "income",
            "credit",
        )

    def create_account(
        self,
        code,
        name,
        account_type,
        normal_balance,
    ):
        return Account.objects.create(
            company=self.company,
            code=code,
            name=name,
            account_type=account_type,
            normal_balance=normal_balance,
            is_group=False,
            active=True,
        )

    def create_posted_entry(self, source_type="", source_id=None):
        entry = create_journal_entry(
            company=self.company,
            journal=self.journal,
            entry_date=date(2026, 12, 10),
            description="Asiento original de prueba",
            source_type=source_type,
            source_id=source_id,
            lines=[
                {
                    "account": self.account_debit,
                    "debit": Decimal("121.00"),
                    "credit": Decimal("0.00"),
                },
                {
                    "account": self.account_credit,
                    "debit": Decimal("0.00"),
                    "credit": Decimal("121.00"),
                },
            ],
        )

        return post_journal_entry(entry)

    def test_reverse_posted_entry(self):
        original = self.create_posted_entry()

        reversal = reverse_journal_entry(
            original,
            reversal_date=date(2026, 12, 11),
        )

        original.refresh_from_db()

        self.assertTrue(original.posted)
        self.assertTrue(reversal.posted)

        self.assertEqual(
            reversal.source_type,
            "journal_entry_reversal",
        )
        self.assertEqual(
            reversal.source_id,
            original.pk,
        )

        self.assertEqual(
            reversal.total_debit,
            Decimal("121.00"),
        )
        self.assertEqual(
            reversal.total_credit,
            Decimal("121.00"),
        )

        self.assertEqual(reversal.lines.count(), 2)

    def test_reversal_swaps_debit_and_credit(self):
        original = self.create_posted_entry()

        reversal = reverse_journal_entry(
            original,
            reversal_date=date(2026, 12, 11),
        )

        original_debit = original.lines.get(
            account=self.account_debit,
        )
        original_credit = original.lines.get(
            account=self.account_credit,
        )

        reversal_debit = reversal.lines.get(
            account=self.account_debit,
        )
        reversal_credit = reversal.lines.get(
            account=self.account_credit,
        )

        self.assertEqual(
            original_debit.debit,
            reversal_debit.credit,
        )
        self.assertEqual(
            original_debit.credit,
            reversal_debit.debit,
        )

        self.assertEqual(
            original_credit.debit,
            reversal_credit.credit,
        )
        self.assertEqual(
            original_credit.credit,
            reversal_credit.debit,
        )

    def test_draft_entry_cannot_be_reversed(self):
        draft = create_journal_entry(
            company=self.company,
            journal=self.journal,
            entry_date=date(2026, 12, 10),
            description="Asiento borrador",
            lines=[
                {
                    "account": self.account_debit,
                    "debit": Decimal("121.00"),
                    "credit": Decimal("0.00"),
                },
                {
                    "account": self.account_credit,
                    "debit": Decimal("0.00"),
                    "credit": Decimal("121.00"),
                },
            ],
        )

        with self.assertRaises(ValidationError):
            reverse_journal_entry(
                draft,
                reversal_date=date(2026, 12, 11),
            )

        self.assertFalse(
            JournalEntry.objects.filter(
                source_type="journal_entry_reversal",
                source_id=draft.pk,
            ).exists()
        )

    def test_entry_cannot_be_reversed_twice(self):
        original = self.create_posted_entry()

        reverse_journal_entry(
            original,
            reversal_date=date(2026, 12, 11),
        )

        with self.assertRaises(ValidationError):
            reverse_journal_entry(
                original,
                reversal_date=date(2026, 12, 12),
            )

        self.assertEqual(
            JournalEntry.objects.filter(
                company=self.company,
                source_type="journal_entry_reversal",
                source_id=original.pk,
            ).count(),
            1,
        )

    def test_sales_payment_advance_entry_cannot_be_reversed(self):
        original = self.create_posted_entry(
            source_type="sales_payment_advance",
            source_id=999,
        )

        entries_before = JournalEntry.objects.count()

        with self.assertRaisesMessage(
            ValidationError,
            "Solo se pueden revertir asientos manuales.",
        ):
            reverse_journal_entry(
                original,
                reversal_date=date(2026, 12, 11),
            )

        self.assertEqual(
            JournalEntry.objects.count(),
            entries_before,
        )

    def test_reversal_entry_cannot_be_reversed(self):
        original = self.create_posted_entry()

        reversal = reverse_journal_entry(
            original,
            reversal_date=date(2026, 12, 11),
        )

        entries_before = JournalEntry.objects.count()

        with self.assertRaises(ValidationError):
            reverse_journal_entry(
                reversal,
                reversal_date=date(2026, 12, 12),
            )

        self.assertEqual(
            JournalEntry.objects.count(),
            entries_before,
        )
