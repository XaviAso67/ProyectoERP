
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.accounts.models import Company
from apps.contacts.models import Contact, PaymentTerm, PaymentTermLine
from apps.catalog.models import Product
from apps.purchases.services import create_purchase_document, add_purchase_line
from apps.accounting.models import Account, Journal
from apps.accounting.purchases_services import post_purchase_bill
from apps.treasury.models import BankAccount
from apps.treasury.services import (
    create_purchase_payment,
    add_purchase_payment_allocation,
    update_purchase_payment_allocation,
    remove_purchase_payment_allocation,
    get_purchase_due_date_available_amount,
    get_purchase_payment_unallocated_amount,
    get_purchase_payment_allocations,
    get_supplier_unpaid_due_dates,
    post_purchase_payment,
    apply_purchase_payment_advance,
)


class PurchasePaymentServicesTests(TestCase):

    def setUp(self):
        self.document_date = date(2026, 12, 4)

        self.company = Company.objects.create(
            name="Empresa pruebas de pagos",
            currency="EUR",
        )

        self.supplier = Contact.objects.create(
            company=self.company,
            code="PRO-PAG-001",
            contact_type=Contact.SUPPLIER,
            name="Proveedor de pruebas",
            legal_name="Proveedor de pruebas S.L.",
            tax_id="B12345678",
        )

        self.product = Product.objects.create(
            company=self.company,
            sku="PROD-PAG-001",
            name="Producto de pruebas de pagos",
            unit="ud",
            purchase_price=Decimal("100.0000"),
            purchase_vat_rate=Decimal("21.00"),
            discount_percent=Decimal("0.00"),
        )

        self.purchase_journal = Journal.objects.create(
            company=self.company,
            code="COM",
            name="Diario de compras",
            journal_type="purchases",
            active=True,
        )

        self.bank_journal = Journal.objects.create(
            company=self.company,
            code="BAN",
            name="Diario de bancos",
            journal_type="bank",
            active=True,
        )

        self.general_journal = Journal.objects.create(
            company=self.company,
            code="GEN",
            name="Diario general",
            journal_type="general",
            active=True,
        )

        self.supplier_account = self.create_account(
            "4000", "Proveedores", "liability", "credit"
        )
        self.advance_account = self.create_account(
            "407", "Anticipos a proveedores", "asset", "debit"
        )
        self.purchase_account = self.create_account(
            "600", "Compras", "expense", "debit"
        )
        self.vat_account = self.create_account(
            "472", "IVA soportado", "asset", "debit"
        )
        self.bank_accounting_account = self.create_account(
            "572000", "Bancos", "asset", "debit"
        )

        self.bank_account = BankAccount.objects.create(
            company=self.company,
            name="Cuenta bancaria de pruebas",
            accounting_account=self.bank_accounting_account,
            journal=self.bank_journal,
            active=True,
            is_default_for_payments=True,
        )

    # ========================================================
    # AUXILIARES
    # ========================================================

    def create_account(self, code, name, account_type, normal_balance):
        return Account.objects.create(
            company=self.company,
            code=code,
            name=name,
            account_type=account_type,
            normal_balance=normal_balance,
            is_group=False,
            active=True,
        )

    def create_bill(self, payment_term=None, supplier=None):
        bill = create_purchase_document(
            company=self.company,
            supplier=supplier or self.supplier,
            document_type="bill",
            document_date=self.document_date,
            payment_term=payment_term,
        )

        add_purchase_line(
            document=bill,
            product=self.product,
            quantity=Decimal("1"),
        )

        post_purchase_bill(self.company, bill)
        bill.refresh_from_db()
        return bill

    def create_payment(self, amount, supplier=None):
        return create_purchase_payment(
            company=self.company,
            supplier=supplier or self.supplier,
            payment_date=self.document_date,
            amount=Decimal(str(amount)),
            payment_method="transfer",
            bank_account=self.bank_account,
            reference="PRUEBA PAGO",
        )

    def create_payment_term(self):
        term = PaymentTerm.objects.create(
            company=self.company,
            name="Pago en dos vencimientos",
        )

        PaymentTermLine.objects.create(
            payment_term=term,
            sequence=1,
            calculation_type="invoice_date",
            days_after=0,
            percentage=Decimal("30.00"),
        )

        PaymentTermLine.objects.create(
            payment_term=term,
            sequence=2,
            calculation_type="invoice_date",
            days_after=30,
            percentage=Decimal("70.00"),
        )

        return term

    # ========================================================
    # 1. CREACIÓN DE PAGOS
    # ========================================================

    def test_create_purchase_payment(self):
        payment = self.create_payment("121.00")

        self.assertEqual(payment.company, self.company)
        self.assertEqual(payment.supplier, self.supplier)
        self.assertEqual(payment.amount, Decimal("121.00"))
        self.assertEqual(payment.status, "draft")
        self.assertTrue(payment.number.startswith("PAG-"))
        self.assertEqual(payment.payment_method, "transfer")
        self.assertEqual(payment.bank_account, self.bank_account)

    def test_payment_number_is_generated_sequentially(self):
        first = self.create_payment("50.00")
        second = self.create_payment("70.00")

        self.assertNotEqual(first.number, second.number)
        self.assertTrue(first.number.startswith("PAG-"))
        self.assertTrue(second.number.startswith("PAG-"))

    def test_payment_with_supplier_from_another_company_fails(self):
        other_company = Company.objects.create(
            name="Otra empresa de pagos",
            currency="EUR",
        )
        other_supplier = Contact.objects.create(
            company=other_company,
            code="PRO-EXT-001",
            contact_type=Contact.SUPPLIER,
            name="Proveedor externo",
        )

        with self.assertRaises(ValidationError):
            self.create_payment("100.00", supplier=other_supplier)

    # ========================================================
    # 2. PAGOS SIN FACTURA: SALDO NO APLICADO
    # ========================================================

    def test_draft_payment_without_allocations_has_unallocated_balance(self):
        payment = self.create_payment("200.00")

        self.assertEqual(
            get_purchase_payment_unallocated_amount(payment),
            Decimal("200.00"),
        )
        self.assertEqual(payment.allocated_amount, Decimal("0.00"))
        self.assertEqual(payment.unallocated_amount, Decimal("200.00"))
        self.assertFalse(payment.is_advance)

    # ========================================================
    # 3. ASIGNACIÓN A VARIOS VENCIMIENTOS
    # ========================================================

    def test_one_payment_can_be_allocated_to_multiple_due_dates(self):
        term = self.create_payment_term()
        bill = self.create_bill(payment_term=term)
        due_dates = list(bill.due_dates.order_by("installment_number"))

        self.assertEqual(len(due_dates), 2)

        payment = self.create_payment("121.00")
        first = add_purchase_payment_allocation(
            payment, due_dates[0], Decimal("36.30")
        )
        second = add_purchase_payment_allocation(
            payment, due_dates[1], Decimal("84.70")
        )

        payment.refresh_from_db()

        self.assertEqual(payment.allocations.count(), 2)
        self.assertEqual(first.amount, Decimal("36.30"))
        self.assertEqual(second.amount, Decimal("84.70"))
        self.assertEqual(
            get_purchase_payment_unallocated_amount(payment),
            Decimal("0.00"),
        )
        self.assertEqual(payment.allocated_amount, Decimal("121.00"))

    # ========================================================
    # 4. VARIOS PAGOS PARA UN MISMO VENCIMIENTO
    # ========================================================

    def test_multiple_payments_can_be_allocated_to_same_due_date(self):
        bill = self.create_bill()
        due = bill.due_dates.get()

        payment_one = self.create_payment("50.00")
        payment_two = self.create_payment("71.00")

        allocation_one = add_purchase_payment_allocation(
            payment_one, due, Decimal("50.00")
        )
        allocation_two = add_purchase_payment_allocation(
            payment_two, due, Decimal("71.00")
        )

        self.assertEqual(allocation_one.due_date, allocation_two.due_date)
        self.assertEqual(due.payment_allocations.count(), 2)
        self.assertEqual(
            get_purchase_due_date_available_amount(due),
            Decimal("0.00"),
        )

    # ========================================================
    # 5. CONTROL DE IMPORTES
    # ========================================================

    def test_allocation_cannot_exceed_due_date_available_amount(self):
        bill = self.create_bill()
        due = bill.due_dates.get()
        payment = self.create_payment("150.00")

        with self.assertRaises(ValidationError):
            add_purchase_payment_allocation(
                payment, due, Decimal("122.00")
            )

        self.assertEqual(payment.allocations.count(), 0)

    def test_allocation_cannot_exceed_payment_amount(self):
        bill = self.create_bill()
        due = bill.due_dates.get()
        payment = self.create_payment("50.00")

        with self.assertRaises(ValidationError):
            add_purchase_payment_allocation(
                payment, due, Decimal("60.00")
            )

        self.assertEqual(payment.allocations.count(), 0)

    def test_two_draft_allocations_cannot_overallocate_due_date(self):
        bill = self.create_bill()
        due = bill.due_dates.get()

        payment_one = self.create_payment("70.00")
        payment_two = self.create_payment("70.00")

        add_purchase_payment_allocation(
            payment_one, due, Decimal("70.00")
        )

        with self.assertRaises(ValidationError):
            add_purchase_payment_allocation(
                payment_two, due, Decimal("60.00")
            )

        self.assertEqual(
            get_purchase_due_date_available_amount(due),
            Decimal("51.00"),
        )

    # ========================================================
    # 6. MODIFICACIÓN Y ELIMINACIÓN DE ASIGNACIONES
    # ========================================================

    def test_draft_allocation_can_be_updated(self):
        bill = self.create_bill()
        due = bill.due_dates.get()
        payment = self.create_payment("100.00")

        allocation = add_purchase_payment_allocation(
            payment, due, Decimal("40.00")
        )
        updated = update_purchase_payment_allocation(
            allocation, Decimal("60.00")
        )

        self.assertEqual(updated.amount, Decimal("60.00"))
        self.assertEqual(
            get_purchase_payment_unallocated_amount(payment),
            Decimal("40.00"),
        )

    def test_draft_allocation_can_be_removed(self):
        bill = self.create_bill()
        due = bill.due_dates.get()
        payment = self.create_payment("100.00")

        allocation = add_purchase_payment_allocation(
            payment, due, Decimal("40.00")
        )
        remove_purchase_payment_allocation(allocation)

        self.assertFalse(payment.allocations.exists())
        self.assertEqual(
            get_purchase_payment_unallocated_amount(payment),
            Decimal("100.00"),
        )

    # ========================================================
    # 7. CONSULTA DE VENCIMIENTOS PENDIENTES
    # ========================================================

    def test_supplier_unpaid_due_dates_returns_posted_bill_due_dates(self):
        bill = self.create_bill()

        result = get_supplier_unpaid_due_dates(
            self.company, self.supplier
        )

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["due_date"], bill.due_dates.get())
        self.assertEqual(
            result[0]["available_amount"],
            Decimal("121.00"),
        )

    # ========================================================
    # 8. CONTABILIZACIÓN DE PAGOS A FACTURAS
    # ========================================================

    def test_post_payment_updates_due_date_and_creates_balanced_entry(self):
        bill = self.create_bill()
        due = bill.due_dates.get()
        payment = self.create_payment("121.00")

        allocation = add_purchase_payment_allocation(
            payment, due, Decimal("121.00")
        )
        payment = post_purchase_payment(payment)

        payment.refresh_from_db()
        due.refresh_from_db()
        allocation.refresh_from_db()

        entry = payment.journal_entry

        self.assertEqual(payment.status, "posted")
        self.assertTrue(entry.posted)
        self.assertEqual(entry.journal_record.code, "BAN")
        self.assertEqual(entry.source_type, "purchase_payment")
        self.assertEqual(entry.source_id, payment.pk)

        # El asiento inicial pertenece al pago.
        self.assertEqual(payment.journal_entry, entry)

        # Las asignaciones iniciales no tienen asiento independiente.
        self.assertIsNone(allocation.application_entry)

        lines = list(entry.lines.select_related("account").order_by("id"))
        self.assertEqual(len(lines), 2)

        supplier_line = next(
            line for line in lines if line.account.code == "4000"
        )
        bank_line = next(
            line for line in lines if line.account.code == "572000"
        )

        self.assertEqual(supplier_line.debit, Decimal("121.00"))
        self.assertEqual(supplier_line.credit, Decimal("0.00"))
        self.assertEqual(supplier_line.contact, self.supplier)
        self.assertEqual(bank_line.debit, Decimal("0.00"))
        self.assertEqual(bank_line.credit, Decimal("121.00"))
        self.assertEqual(entry.total_debit, Decimal("121.00"))
        self.assertEqual(entry.total_credit, Decimal("121.00"))

        self.assertEqual(due.amount_paid, Decimal("121.00"))
        self.assertEqual(due.pending_amount, Decimal("0.00"))
        self.assertEqual(
            get_purchase_due_date_available_amount(due),
            Decimal("0.00"),
        )

    def test_post_payment_splits_invoice_payment_and_supplier_advance(self):
        bill = self.create_bill()
        due = bill.due_dates.get()
        payment = self.create_payment("150.00")

        allocation = add_purchase_payment_allocation(
            payment, due, Decimal("50.00")
        )
        payment = post_purchase_payment(payment)

        payment.refresh_from_db()
        due.refresh_from_db()
        allocation.refresh_from_db()

        entry = payment.journal_entry
        lines = list(entry.lines.select_related("account").order_by("id"))

        supplier_line = next(
            line for line in lines if line.account.code == "4000"
        )
        advance_line = next(
            line for line in lines if line.account.code == "407"
        )
        bank_line = next(
            line for line in lines if line.account.code == "572000"
        )

        self.assertEqual(supplier_line.debit, Decimal("50.00"))
        self.assertEqual(advance_line.debit, Decimal("100.00"))
        self.assertEqual(bank_line.credit, Decimal("150.00"))
        self.assertEqual(entry.total_debit, Decimal("150.00"))
        self.assertEqual(entry.total_credit, Decimal("150.00"))

        # La asignación inicial está cubierta por el asiento del pago.
        self.assertIsNone(allocation.application_entry)

        self.assertEqual(due.amount_paid, Decimal("50.00"))
        self.assertEqual(
            get_purchase_payment_unallocated_amount(payment),
            Decimal("100.00"),
        )
        self.assertTrue(payment.is_advance)

    # ========================================================
    # 9. APLICACIÓN POSTERIOR DE ANTICIPOS
    # ========================================================

    def test_apply_advance_creates_entry_and_updates_balances(self):
        payment = self.create_payment("100.00")
        payment = post_purchase_payment(payment)
        payment.refresh_from_db()

        bill = self.create_bill()
        due = bill.due_dates.get()

        allocation = apply_purchase_payment_advance(
            payment=payment,
            due_date=due,
            amount=Decimal("54.45"),
        )

        payment.refresh_from_db()
        due.refresh_from_db()
        allocation.refresh_from_db()

        entry = allocation.application_entry

        self.assertEqual(allocation.amount, Decimal("54.45"))
        self.assertEqual(allocation.payment, payment)
        self.assertEqual(allocation.due_date, due)

        # Las aplicaciones posteriores sí tienen su propio asiento.
        self.assertIsNotNone(entry)
        self.assertTrue(entry.posted)
        self.assertEqual(entry.journal_record.code, "GEN")
        self.assertEqual(
            entry.source_type,
            "purchase_payment_advance",
        )
        self.assertEqual(
            entry.external_reference,
            f"Pago {payment.number} | Vencimiento {due.pk}",
        )

        lines = list(entry.lines.select_related("account").order_by("id"))
        self.assertEqual(len(lines), 2)

        supplier_line = next(
            line for line in lines if line.account.code == "4000"
        )
        advance_line = next(
            line for line in lines if line.account.code == "407"
        )

        self.assertEqual(supplier_line.debit, Decimal("54.45"))
        self.assertEqual(supplier_line.credit, Decimal("0.00"))
        self.assertEqual(advance_line.debit, Decimal("0.00"))
        self.assertEqual(advance_line.credit, Decimal("54.45"))
        self.assertEqual(supplier_line.contact, self.supplier)
        self.assertEqual(advance_line.contact, self.supplier)
        self.assertEqual(entry.total_debit, Decimal("54.45"))
        self.assertEqual(entry.total_credit, Decimal("54.45"))

        self.assertEqual(due.amount_paid, Decimal("54.45"))
        self.assertEqual(due.pending_amount, Decimal("66.55"))
        self.assertEqual(
            get_purchase_due_date_available_amount(due),
            Decimal("66.55"),
        )
        self.assertEqual(
            get_purchase_payment_unallocated_amount(payment),
            Decimal("45.55"),
        )

    def test_advance_application_cannot_exceed_available_advance(self):
        payment = self.create_payment("100.00")
        payment = post_purchase_payment(payment)

        bill = self.create_bill()
        due = bill.due_dates.get()

        with self.assertRaises(ValidationError):
            apply_purchase_payment_advance(
                payment=payment,
                due_date=due,
                amount=Decimal("100.01"),
            )

        payment.refresh_from_db()
        due.refresh_from_db()

        self.assertEqual(
            get_purchase_payment_unallocated_amount(payment),
            Decimal("100.00"),
        )
        self.assertEqual(due.amount_paid, Decimal("0.00"))
        self.assertFalse(payment.allocations.exists())

    def test_advance_cannot_be_applied_twice_to_same_due_date(self):
        payment = self.create_payment("100.00")
        payment = post_purchase_payment(payment)

        bill = self.create_bill()
        due = bill.due_dates.get()

        apply_purchase_payment_advance(
            payment=payment,
            due_date=due,
            amount=Decimal("40.00"),
        )

        with self.assertRaises(ValidationError):
            apply_purchase_payment_advance(
                payment=payment,
                due_date=due,
                amount=Decimal("10.00"),
            )

        payment.refresh_from_db()
        due.refresh_from_db()

        self.assertEqual(
            get_purchase_payment_unallocated_amount(payment),
            Decimal("60.00"),
        )
        self.assertEqual(due.amount_paid, Decimal("40.00"))
        self.assertEqual(payment.allocations.count(), 1)

    def test_allocation_list_returns_related_bill_and_supplier(self):
        bill = self.create_bill()
        due = bill.due_dates.get()
        payment = self.create_payment("50.00")
        add_purchase_payment_allocation(
            payment, due, Decimal("50.00")
        )

        allocations = list(get_purchase_payment_allocations(payment))

        self.assertEqual(len(allocations), 1)
        self.assertEqual(allocations[0].due_date.invoice, bill)
        self.assertEqual(
            allocations[0].due_date.invoice.supplier,
            self.supplier,
        )
