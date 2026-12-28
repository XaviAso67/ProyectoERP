
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.accounts.models import Company
from apps.contacts.models import Contact, PaymentTerm, PaymentTermLine
from apps.catalog.models import Product
from apps.purchases.models import PurchaseDocument, PurchaseLine
from apps.purchases.services import (
    create_purchase_document,
    add_purchase_line,
)
from apps.accounting.models import (
    Account,
    Journal,
    JournalEntry,
    JournalLine,
)
from apps.accounting.purchases_services import post_purchase_bill


class PurchasePostingTestCase(TestCase):

    def setUp(self):
        self.company = Company.objects.create(
            name="Empresa de pruebas contables",
            currency="EUR",
            active=True,
        )

        self.supplier = Contact.objects.create(
            company=self.company,
            code="PROV001",
            name="Proveedor de pruebas",
            contact_type="supplier",
            active=True,
        )

        self.journal = Journal.objects.create(
            company=self.company,
            code="COM",
            name="Diario de compras",
            journal_type="purchases",
            active=True,
        )

        self.supplier_account = self.create_account(
            "4000",
            "Proveedores (euros)",
            "liability",
        )

        self.purchase_account = self.create_account(
            "600",
            "Compras de mercaderías",
            "expense",
        )

        self.vat_account = self.create_account(
            "472",
            "Hacienda Pública, IVA soportado",
            "asset",
        )

    def create_account(self, code, name, account_type):
        return Account.objects.create(
            company=self.company,
            code=code,
            name=name,
            account_type=account_type,
            normal_balance=(
                "credit" if account_type == "liability" else "debit"
            ),
            is_group=False,
            active=True,
        )

    def create_bill(self, vat_rate=21, quantity=1, price=100):
        bill = create_purchase_document(
            company=self.company,
            supplier=self.supplier,
            document_type="bill",
            document_date=date(2026, 12, 4),
        )

        add_purchase_line(
            document=bill,
            description="Material de pruebas",
            quantity=quantity,
            unit_price=price,
            discount_percent=0,
            vat_rate=vat_rate,
            unit="unidad",
        )

        return bill

    def create_payment_term_30_60_90(self):
        term = PaymentTerm.objects.create(
            company=self.company,
            name="30 / 60 / 90 días",
            description="Tres vencimientos de pago.",
            active=True,
        )

        PaymentTermLine.objects.create(
            payment_term=term,
            sequence=1,
            calculation_type="invoice_date",
            days_after=30,
            percentage=Decimal("33.33"),
        )

        PaymentTermLine.objects.create(
            payment_term=term,
            sequence=2,
            calculation_type="invoice_date",
            days_after=60,
            percentage=Decimal("33.33"),
        )

        PaymentTermLine.objects.create(
            payment_term=term,
            sequence=3,
            calculation_type="invoice_date",
            days_after=90,
            percentage=Decimal("33.34"),
        )

        self.supplier.payment_term = term
        self.supplier.save()

        return term

    def test_post_bill_creates_balanced_entry(self):
        bill = self.create_bill()

        entry = post_purchase_bill(
            company=self.company,
            bill=bill,
        )

        bill.refresh_from_db()

        self.assertEqual(bill.status, "posted")
        self.assertTrue(entry.posted)
        self.assertEqual(entry.journal_record, self.journal)

        self.assertEqual(
            entry.total_debit,
            Decimal("121.00"),
        )
        self.assertEqual(
            entry.total_credit,
            Decimal("121.00"),
        )

        self.assertEqual(
            entry.total_debit,
            entry.total_credit,
        )

        lines = list(
            JournalLine.objects.filter(entry=entry)
            .select_related("account")
            .order_by("position", "id")
        )

        self.assertEqual(len(lines), 3)

        amounts = {
            line.account.code: (
                line.debit,
                line.credit,
            )
            for line in lines
        }

        self.assertEqual(
            amounts["600"],
            (Decimal("100.00"), Decimal("0.00")),
        )
        self.assertEqual(
            amounts["472"],
            (Decimal("21.00"), Decimal("0.00")),
        )
        self.assertEqual(
            amounts["4000"],
            (Decimal("0.00"), Decimal("121.00")),
        )

    def test_bill_cannot_be_posted_twice(self):
        bill = self.create_bill()

        post_purchase_bill(
            company=self.company,
            bill=bill,
        )

        with self.assertRaises(ValidationError):
            post_purchase_bill(
                company=self.company,
                bill=bill,
            )

        self.assertEqual(
            JournalEntry.objects.filter(
                company=self.company,
                source_type="purchase_bill",
                source_id=bill.pk,
            ).count(),
            1,
        )

    def test_quote_cannot_be_posted(self):
        quote = create_purchase_document(
            company=self.company,
            supplier=self.supplier,
            document_type="quote",
            document_date=date(2026, 12, 4),
        )

        with self.assertRaises(ValidationError):
            post_purchase_bill(
                company=self.company,
                bill=quote,
            )

        self.assertEqual(quote.status, "draft")

    def test_bill_with_multiple_vat_rates(self):
        bill = create_purchase_document(
            company=self.company,
            supplier=self.supplier,
            document_type="bill",
            document_date=date(2026, 12, 4),
        )

        add_purchase_line(
            document=bill,
            description="Producto IVA general",
            quantity=1,
            unit_price=100,
            vat_rate=21,
            unit="unidad",
        )

        add_purchase_line(
            document=bill,
            description="Producto IVA reducido",
            quantity=1,
            unit_price=100,
            vat_rate=10,
            unit="unidad",
        )

        entry = post_purchase_bill(
            company=self.company,
            bill=bill,
        )

        bill.refresh_from_db()

        self.assertEqual(bill.status, "posted")
        self.assertEqual(
            entry.total_debit,
            Decimal("231.00"),
        )
        self.assertEqual(
            entry.total_credit,
            Decimal("231.00"),
        )

        purchase_lines = JournalLine.objects.filter(
            entry=entry,
            account=self.purchase_account,
        )

        vat_lines = JournalLine.objects.filter(
            entry=entry,
            account=self.vat_account,
        )

        supplier_lines = JournalLine.objects.filter(
            entry=entry,
            account=self.supplier_account,
        )

        self.assertEqual(purchase_lines.count(), 2)
        self.assertEqual(vat_lines.count(), 2)
        self.assertEqual(supplier_lines.count(), 1)

    def test_draft_bill_without_lines_cannot_be_posted(self):
        bill = create_purchase_document(
            company=self.company,
            supplier=self.supplier,
            document_type="bill",
            document_date=date(2026, 12, 4),
        )

        with self.assertRaises(ValidationError):
            post_purchase_bill(
                company=self.company,
                bill=bill,
            )

        bill.refresh_from_db()
        self.assertEqual(bill.status, "draft")

        self.assertEqual(
            JournalEntry.objects.filter(
                company=self.company,
                source_type="purchase_bill",
                source_id=bill.pk,
            ).count(),
            0,
        )

    def test_payment_term_generates_three_correct_due_dates(self):
        self.create_payment_term_30_60_90()
        bill = self.create_bill()

        post_purchase_bill(
            company=self.company,
            bill=bill,
        )

        bill.refresh_from_db()
        due_dates = list(
            bill.due_dates.order_by("installment_number")
        )

        self.assertEqual(len(due_dates), 3)

        self.assertEqual(
            [item.due_date for item in due_dates],
            [
                date(2027, 1, 3),
                date(2027, 2, 2),
                date(2027, 3, 4),
            ],
        )

        self.assertEqual(
            [item.amount for item in due_dates],
            [
                Decimal("40.33"),
                Decimal("40.33"),
                Decimal("40.34"),
            ],
        )

    def test_due_dates_sum_equals_bill_total(self):
        self.create_payment_term_30_60_90()
        bill = self.create_bill()

        post_purchase_bill(
            company=self.company,
            bill=bill,
        )

        bill.refresh_from_db()

        total_due_dates = sum(
            (
                item.amount
                for item in bill.due_dates.all()
            ),
            Decimal("0.00"),
        )

        self.assertEqual(total_due_dates, bill.total)

    def test_bill_without_payment_term_generates_one_due_date(self):
        bill = self.create_bill()

        post_purchase_bill(
            company=self.company,
            bill=bill,
        )

        bill.refresh_from_db()
        due_dates = list(bill.due_dates.all())

        self.assertEqual(len(due_dates), 1)
        self.assertEqual(
            due_dates[0].amount,
            bill.total,
        )
        self.assertEqual(
            due_dates[0].due_date,
            bill.document_date,
        )
        self.assertEqual(
            due_dates[0].amount_paid,
            Decimal("0.00"),
        )
