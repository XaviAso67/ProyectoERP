
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.accounts.models import Company
from apps.contacts.models import (
    Contact,
    PaymentTerm,
    PaymentTermLine,
)
from apps.catalog.models import Product
from apps.sales.models import SalesDocument, SalesDueDate
from apps.sales.services import create_sales_document, add_sales_line

from apps.accounting.models import Account, Journal, JournalEntry
from apps.accounting.sales_services import post_sales_invoice


class SalesInvoicePostingTests(TestCase):

    def setUp(self):
        self.company = Company.objects.create(
            name="Empresa pruebas contabilización",
        )

        self.customer = Contact.objects.create(
            company=self.company,
            code="CLI-CONT-001",
            contact_type=Contact.CUSTOMER,
            name="Cliente contabilización",
            legal_name="Cliente contabilización S.L.",
            tax_id="B12345678",
        )

        self.product = Product.objects.create(
            company=self.company,
            sku="PROD-CONT-001",
            name="Producto contabilización",
            unit="ud",
            sale_price=Decimal("100.0000"),
            sale_vat_rate=Decimal("21.00"),
            discount_percent=Decimal("0.00"),
        )

        self.journal = Journal.objects.create(
            company=self.company,
            code="VEN",
            name="Diario de ventas",
            journal_type="sales",
            active=True,
        )

        self.customer_account = self.create_account(
            "4300",
            "Clientes",
            "asset",
            "debit",
        )

        self.sales_account = self.create_account(
            "700",
            "Ventas de mercaderías",
            "income",
            "credit",
        )

        self.vat_account = self.create_account(
            "477",
            "IVA repercutido",
            "liability",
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

    def create_invoice(
        self,
        status="issued",
        document_date=date(2026, 12, 4),
    ):
        invoice = create_sales_document(
            company=self.company,
            customer=self.customer,
            document_type="invoice",
            document_date=document_date,
        )

        add_sales_line(
            document=invoice,
            product=self.product,
            quantity=Decimal("1"),
        )

        SalesDocument.objects.filter(
            pk=invoice.pk
        ).update(status=status)

        invoice.refresh_from_db()
        return invoice

    def create_payment_term(self, name, lines):
        term = PaymentTerm.objects.create(
            company=self.company,
            name=name,
        )

        for index, line_data in enumerate(lines, start=1):
            PaymentTermLine.objects.create(
                payment_term=term,
                sequence=index,
                **line_data,
            )

        return term

    # ========================================================
    # CONTABILIZACIÓN
    # ========================================================

    def test_post_invoice_creates_balanced_entry(self):
        invoice = self.create_invoice()

        entry = post_sales_invoice(
            self.company,
            invoice,
        )

        invoice.refresh_from_db()
        entry.refresh_from_db()

        self.assertEqual(invoice.status, "posted")
        self.assertTrue(entry.posted)
        self.assertEqual(entry.source_type, "sales_invoice")
        self.assertEqual(entry.source_id, invoice.pk)
        self.assertEqual(entry.journal_record, self.journal)

        self.assertEqual(
            entry.total_debit,
            Decimal("121.00"),
        )
        self.assertEqual(
            entry.total_credit,
            Decimal("121.00"),
        )

        self.assertEqual(entry.lines.count(), 3)

        debit_line = entry.lines.get(
            account=self.customer_account,
        )
        self.assertEqual(
            debit_line.debit,
            Decimal("121.00"),
        )

        sales_line = entry.lines.get(
            account=self.sales_account,
        )
        self.assertEqual(
            sales_line.credit,
            Decimal("100.00"),
        )

        vat_line = entry.lines.get(
            account=self.vat_account,
        )
        self.assertEqual(
            vat_line.credit,
            Decimal("21.00"),
        )

    def test_customer_accounting_line_is_linked_to_invoice_customer(self):
        invoice = self.create_invoice()

        entry = post_sales_invoice(
            self.company,
            invoice,
        )

        customer_line = entry.lines.get(
            account=self.customer_account,
        )
        sales_line = entry.lines.get(
            account=self.sales_account,
        )
        vat_line = entry.lines.get(
            account=self.vat_account,
        )

        self.assertEqual(
            customer_line.contact_id,
            invoice.customer_id,
        )

        self.assertEqual(
            customer_line.contact,
            self.customer,
        )

        self.assertIsNone(sales_line.contact_id)
        self.assertIsNone(vat_line.contact_id)

    def test_invoice_cannot_be_posted_twice(self):
        invoice = self.create_invoice()

        post_sales_invoice(self.company, invoice)

        with self.assertRaises(ValidationError):
            post_sales_invoice(self.company, invoice)

        self.assertEqual(
            JournalEntry.objects.filter(
                company=self.company,
                source_type="sales_invoice",
                source_id=invoice.pk,
            ).count(),
            1,
        )

    def test_draft_invoice_cannot_be_posted(self):
        invoice = self.create_invoice(status="draft")

        with self.assertRaises(ValidationError):
            post_sales_invoice(self.company, invoice)

        invoice.refresh_from_db()

        self.assertEqual(invoice.status, "draft")

        self.assertFalse(
            JournalEntry.objects.filter(
                company=self.company,
                source_type="sales_invoice",
                source_id=invoice.pk,
            ).exists()
        )

    def test_invoice_with_multiple_vat_rates_creates_separate_lines(self):
        invoice = create_sales_document(
            company=self.company,
            customer=self.customer,
            document_type="invoice",
            document_date=date(2026, 12, 4),
        )

        add_sales_line(
            document=invoice,
            product=self.product,
            quantity=Decimal("1"),
            vat_rate=Decimal("21.00"),
        )

        add_sales_line(
            document=invoice,
            product=self.product,
            quantity=Decimal("1"),
            vat_rate=Decimal("10.00"),
        )

        SalesDocument.objects.filter(
            pk=invoice.pk
        ).update(status="issued")

        invoice.refresh_from_db()

        entry = post_sales_invoice(
            self.company,
            invoice,
        )

        sales_lines = entry.lines.filter(
            account=self.sales_account,
        )

        vat_lines = entry.lines.filter(
            account=self.vat_account,
        )

        self.assertEqual(sales_lines.count(), 2)
        self.assertEqual(vat_lines.count(), 2)

        self.assertEqual(
            sum(
                (line.credit for line in sales_lines),
                Decimal("0.00"),
            ),
            Decimal("200.00"),
        )

        self.assertEqual(
            sum(
                (line.credit for line in vat_lines),
                Decimal("0.00"),
            ),
            Decimal("31.00"),
        )

        self.assertEqual(
            entry.total_debit,
            Decimal("231.00"),
        )
        self.assertEqual(
            entry.total_credit,
            Decimal("231.00"),
        )

    # ========================================================
    # VENCIMIENTOS
    # ========================================================

    def test_invoice_without_payment_term_creates_one_due_date(self):
        invoice = self.create_invoice()

        post_sales_invoice(self.company, invoice)

        due_dates = invoice.due_dates.all()

        self.assertEqual(due_dates.count(), 1)

        due = due_dates.get()

        self.assertEqual(
            due.amount,
            Decimal("121.00"),
        )
        self.assertEqual(
            due.amount_paid,
            Decimal("0.00"),
        )
        self.assertEqual(
            due.due_date,
            date(2026, 12, 4),
        )

    def test_payment_term_with_30_and_70_percent(self):
        invoice = self.create_invoice()

        term = self.create_payment_term(
            "30 y 70 por ciento",
            [
                {
                    "calculation_type": "invoice_date",
                    "days_after": 0,
                    "percentage": Decimal("30.00"),
                },
                {
                    "calculation_type": "invoice_date",
                    "days_after": 30,
                    "percentage": Decimal("70.00"),
                },
            ],
        )

        invoice.payment_term = term
        invoice.payment_term_name = term.name
        invoice.save()

        post_sales_invoice(self.company, invoice)

        due_dates = list(
            invoice.due_dates.order_by("installment_number")
        )

        self.assertEqual(len(due_dates), 2)

        self.assertEqual(
            due_dates[0].amount,
            Decimal("36.30"),
        )
        self.assertEqual(
            due_dates[1].amount,
            Decimal("84.70"),
        )

        self.assertEqual(
            sum(
                (due.amount for due in due_dates),
                Decimal("0.00"),
            ),
            Decimal("121.00"),
        )

    def test_payment_term_30_60_90_days_with_exact_rounding(self):
        invoice = self.create_invoice(
            document_date=date(2026, 12, 4),
        )

        term = self.create_payment_term(
            "30 / 60 / 90 días",
            [
                {
                    "calculation_type": "invoice_date",
                    "days_after": 30,
                    "percentage": Decimal("33.33"),
                },
                {
                    "calculation_type": "invoice_date",
                    "days_after": 60,
                    "percentage": Decimal("33.33"),
                },
                {
                    "calculation_type": "invoice_date",
                    "days_after": 90,
                    "percentage": Decimal("33.34"),
                },
            ],
        )

        invoice.payment_term = term
        invoice.payment_term_name = term.name
        invoice.save()

        post_sales_invoice(self.company, invoice)

        due_dates = list(
            invoice.due_dates.order_by("installment_number")
        )

        self.assertEqual(len(due_dates), 3)

        self.assertEqual(
            [due.due_date for due in due_dates],
            [
                date(2027, 1, 3),
                date(2027, 2, 2),
                date(2027, 3, 4),
            ],
        )

        self.assertEqual(
            [due.amount for due in due_dates],
            [
                Decimal("40.33"),
                Decimal("40.33"),
                Decimal("40.34"),
            ],
        )

        self.assertEqual(
            sum(
                (due.amount for due in due_dates),
                Decimal("0.00"),
            ),
            invoice.total,
        )

        self.assertEqual(
            sum(
                (due.amount_paid for due in due_dates),
                Decimal("0.00"),
            ),
            Decimal("0.00"),
        )

    def test_payment_term_with_fixed_amounts(self):
        invoice = self.create_invoice()

        term = self.create_payment_term(
            "Importes fijos",
            [
                {
                    "calculation_type": "invoice_date",
                    "days_after": 0,
                    "fixed_amount": Decimal("40.00"),
                },
                {
                    "calculation_type": "invoice_date",
                    "days_after": 30,
                    "fixed_amount": Decimal("81.00"),
                },
            ],
        )

        invoice.payment_term = term
        invoice.payment_term_name = term.name
        invoice.save()

        post_sales_invoice(self.company, invoice)

        due_dates = list(
            invoice.due_dates.order_by("installment_number")
        )

        self.assertEqual(len(due_dates), 2)
        self.assertEqual(
            due_dates[0].amount,
            Decimal("40.00"),
        )
        self.assertEqual(
            due_dates[1].amount,
            Decimal("81.00"),
        )

    def test_payment_term_calculates_all_three_date_types(self):
        invoice = self.create_invoice(
            document_date=date(2026, 12, 10),
        )

        term = self.create_payment_term(
            "Prueba de fechas",
            [
                {
                    "calculation_type": "invoice_date",
                    "days_after": 30,
                    "fixed_amount": Decimal("40.00"),
                },
                {
                    "calculation_type": "end_of_month",
                    "days_after": 30,
                    "fixed_amount": Decimal("40.00"),
                },
                {
                    "calculation_type": "fixed_day",
                    "fixed_day": 5,
                    "fixed_amount": Decimal("41.00"),
                },
            ],
        )

        invoice.payment_term = term
        invoice.payment_term_name = term.name
        invoice.save()

        post_sales_invoice(self.company, invoice)

        due_dates = list(
            invoice.due_dates.order_by("installment_number")
        )

        self.assertEqual(
            due_dates[0].due_date,
            date(2027, 1, 9),
        )
        self.assertEqual(
            due_dates[1].due_date,
            date(2027, 1, 30),
        )
        self.assertEqual(
            due_dates[2].due_date,
            date(2027, 1, 5),
        )

    def test_payment_term_with_incorrect_total_is_rejected(self):
        invoice = self.create_invoice()

        term = self.create_payment_term(
            "Condición incorrecta",
            [
                {
                    "calculation_type": "invoice_date",
                    "days_after": 0,
                    "percentage": Decimal("50.00"),
                },
            ],
        )

        invoice.payment_term = term
        invoice.payment_term_name = term.name
        invoice.save()

        with self.assertRaises(ValidationError):
            post_sales_invoice(self.company, invoice)

        invoice.refresh_from_db()

        self.assertEqual(invoice.status, "issued")

        self.assertFalse(invoice.due_dates.exists())

        self.assertFalse(
            JournalEntry.objects.filter(
                company=self.company,
                source_type="sales_invoice",
                source_id=invoice.pk,
            ).exists()
        )

    def test_posted_invoice_due_date_cannot_be_modified_or_deleted(self):
        invoice = self.create_invoice()

        post_sales_invoice(self.company, invoice)

        due = invoice.due_dates.get()
        original_date = due.due_date

        due.due_date = date(2027, 1, 15)

        with self.assertRaises(ValidationError):
            due.save()

        due.refresh_from_db()

        self.assertEqual(due.due_date, original_date)

        with self.assertRaises(ValidationError):
            due.delete()

        self.assertTrue(
            SalesDueDate.objects.filter(pk=due.pk).exists()
        )
