
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.accounts.models import Company
from apps.contacts.models import Contact, PaymentTerm, PaymentTermLine
from apps.catalog.models import Product
from apps.sales.services import create_sales_document, add_sales_line
from apps.accounting.models import Account, Journal
from apps.accounting.sales_services import post_sales_invoice
from apps.treasury.models import BankAccount
from apps.treasury.services import (
    create_sales_payment,
    add_payment_allocation,
    update_payment_allocation,
    remove_payment_allocation,
    get_due_date_available_amount,
    get_payment_unallocated_amount,
    get_customer_unpaid_due_dates,
    post_sales_payment,
    apply_sales_payment_advance,
)


class SalesPaymentServicesTests(TestCase):

    def setUp(self):
        self.document_date = date(2026, 12, 4)

        self.company = Company.objects.create(
            name="Empresa pruebas de cobros",
            currency="EUR",
        )

        self.customer = Contact.objects.create(
            company=self.company,
            code="CLI-COB-001",
            contact_type=Contact.CUSTOMER,
            name="Cliente de pruebas de cobros",
            legal_name="Cliente de pruebas de cobros S.L.",
            tax_id="B12345678",
        )

        self.product = Product.objects.create(
            company=self.company,
            sku="PROD-COB-001",
            name="Producto de pruebas de cobros",
            unit="ud",
            sale_price=Decimal("100.0000"),
            sale_vat_rate=Decimal("21.00"),
            discount_percent=Decimal("0.00"),
        )

        self.sales_journal = Journal.objects.create(
            company=self.company,
            code="VEN",
            name="Diario de ventas",
            journal_type="sales",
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

        self.customer_account = self.create_account(
            "4300",
            "Clientes",
            "asset",
            "debit",
        )

        self.advance_account = self.create_account(
            "438",
            "Anticipos de clientes",
            "liability",
            "credit",
        )

        self.sales_account = self.create_account(
            "700",
            "Ventas",
            "income",
            "credit",
        )

        self.vat_account = self.create_account(
            "477",
            "IVA repercutido",
            "liability",
            "credit",
        )

        self.bank_accounting_account = self.create_account(
            "572000",
            "Bancos",
            "asset",
            "debit",
        )

        self.bank_account = BankAccount.objects.create(
            company=self.company,
            name="Cuenta bancaria de pruebas",
            accounting_account=self.bank_accounting_account,
            journal=self.bank_journal,
            active=True,
            is_default_for_receipts=True,
        )

    # ========================================================
    # AUXILIARES
    # ========================================================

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

    def create_invoice(self, payment_term=None):
        invoice = create_sales_document(
            company=self.company,
            customer=self.customer,
            document_type="invoice",
            document_date=self.document_date,
        )

        add_sales_line(
            document=invoice,
            product=self.product,
            quantity=Decimal("1"),
        )

        if payment_term:
            # Actualizamos exclusivamente las condiciones de pago.
            # No usamos invoice.save() porque podría sobrescribir
            # los totales que acaba de calcular add_sales_line().
            invoice.__class__.objects.filter(
                pk=invoice.pk
            ).update(
                payment_term_id=payment_term.pk,
                payment_term_name=payment_term.name,
            )

        # La factura debe estar emitida antes de contabilizarla.
        invoice.__class__.objects.filter(
            pk=invoice.pk
        ).update(status="issued")

        invoice.refresh_from_db()

        post_sales_invoice(
            self.company,
            invoice,
        )

        invoice.refresh_from_db()
        return invoice

    def create_payment_term(self):
        term = PaymentTerm.objects.create(
            company=self.company,
            name="Cobro en dos vencimientos",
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

    def create_payment(self, amount, customer=None):
        return create_sales_payment(
            company=self.company,
            customer=customer or self.customer,
            payment_date=self.document_date,
            amount=Decimal(str(amount)),
            payment_method="transfer",
            bank_account=self.bank_account,
            reference="PRUEBA COBRO",
        )

    def create_external_invoice(self, company, customer):
        product = Product.objects.create(
            company=company,
            sku="PROD-EXT-001",
            name="Producto externo",
            unit="ud",
            sale_price=Decimal("100.0000"),
            sale_vat_rate=Decimal("21.00"),
            discount_percent=Decimal("0.00"),
        )

        Journal.objects.create(
            company=company,
            code="VEN",
            name="Diario de ventas externo",
            journal_type="sales",
            active=True,
        )

        for code, name, account_type, normal_balance in [
            ("4300", "Clientes", "asset", "debit"),
            ("700", "Ventas", "income", "credit"),
            ("477", "IVA repercutido", "liability", "credit"),
        ]:
            Account.objects.create(
                company=company,
                code=code,
                name=name,
                account_type=account_type,
                normal_balance=normal_balance,
                is_group=False,
                active=True,
            )

        invoice = create_sales_document(
            company=company,
            customer=customer,
            document_type="invoice",
            document_date=self.document_date,
        )

        add_sales_line(
            document=invoice,
            product=product,
            quantity=Decimal("1"),
        )

        invoice.__class__.objects.filter(
            pk=invoice.pk
        ).update(status="issued")

        invoice.refresh_from_db()

        post_sales_invoice(
            company,
            invoice,
        )

        invoice.refresh_from_db()
        return invoice

    # ========================================================
    # 1. CREACIÓN DE COBROS
    # ========================================================

    def test_create_sales_payment(self):
        payment = self.create_payment("121.00")

        self.assertEqual(payment.company, self.company)
        self.assertEqual(payment.customer, self.customer)
        self.assertEqual(payment.amount, Decimal("121.00"))
        self.assertEqual(payment.status, "draft")
        self.assertTrue(payment.number)
        self.assertEqual(payment.payment_method, "transfer")
        self.assertEqual(payment.bank_account, self.bank_account)

    def test_payment_number_is_generated_sequentially(self):
        first = self.create_payment("50.00")
        second = self.create_payment("70.00")

        self.assertNotEqual(first.number, second.number)
        self.assertTrue(first.number.startswith("COB-"))
        self.assertTrue(second.number.startswith("COB-"))

    def test_payment_with_customer_from_another_company_fails(self):
        other_company = Company.objects.create(
            name="Otra empresa de cobros",
            currency="EUR",
        )

        other_customer = Contact.objects.create(
            company=other_company,
            code="CLI-COB-OTHER",
            contact_type=Contact.CUSTOMER,
            name="Cliente externo",
        )

        with self.assertRaises(ValidationError):
            self.create_payment(
                "100.00",
                customer=other_customer,
            )

    # ========================================================
    # 2. COBROS SIN FACTURA: SALDO NO APLICADO
    # ========================================================

    def test_draft_payment_without_allocations_has_unallocated_balance(self):
        payment = self.create_payment("200.00")

        self.assertEqual(
            get_payment_unallocated_amount(payment),
            Decimal("200.00"),
        )

        self.assertEqual(
            payment.allocated_amount,
            Decimal("0.00"),
        )

        self.assertEqual(
            payment.unallocated_amount,
            Decimal("200.00"),
        )

        # Un cobro en borrador todavía no es un anticipo contabilizado.
        self.assertFalse(payment.is_advance)

    # ========================================================
    # 3. ASIGNACIÓN A VARIOS VENCIMIENTOS
    # ========================================================

    def test_one_payment_can_be_allocated_to_multiple_due_dates(self):
        term = self.create_payment_term()
        invoice = self.create_invoice(payment_term=term)

        due_dates = list(
            invoice.due_dates.order_by("installment_number")
        )

        self.assertEqual(len(due_dates), 2)

        payment = self.create_payment("121.00")

        first_allocation = add_payment_allocation(
            payment,
            due_dates[0],
            Decimal("36.30"),
        )

        second_allocation = add_payment_allocation(
            payment,
            due_dates[1],
            Decimal("84.70"),
        )

        payment.refresh_from_db()

        self.assertEqual(
            payment.allocations.count(),
            2,
        )

        self.assertEqual(
            first_allocation.amount,
            Decimal("36.30"),
        )

        self.assertEqual(
            second_allocation.amount,
            Decimal("84.70"),
        )

        self.assertEqual(
            get_payment_unallocated_amount(payment),
            Decimal("0.00"),
        )

        self.assertEqual(
            payment.allocated_amount,
            Decimal("121.00"),
        )

    # ========================================================
    # 4. VARIOS COBROS PARA UN MISMO VENCIMIENTO
    # ========================================================

    def test_multiple_payments_can_be_allocated_to_same_due_date(self):
        invoice = self.create_invoice()
        due = invoice.due_dates.get()

        payment_one = self.create_payment("50.00")
        payment_two = self.create_payment("71.00")

        allocation_one = add_payment_allocation(
            payment_one,
            due,
            Decimal("50.00"),
        )

        allocation_two = add_payment_allocation(
            payment_two,
            due,
            Decimal("71.00"),
        )

        self.assertEqual(
            allocation_one.due_date,
            allocation_two.due_date,
        )

        self.assertEqual(
            due.payment_allocations.count(),
            2,
        )

        self.assertEqual(
            get_due_date_available_amount(due),
            Decimal("0.00"),
        )

    # ========================================================
    # 5. CONTROL DE IMPORTES
    # ========================================================

    def test_allocation_cannot_exceed_due_date_available_amount(self):
        invoice = self.create_invoice()
        due = invoice.due_dates.get()

        payment = self.create_payment("150.00")

        with self.assertRaises(ValidationError):
            add_payment_allocation(
                payment,
                due,
                Decimal("122.00"),
            )

        self.assertEqual(
            payment.allocations.count(),
            0,
        )

    def test_allocation_cannot_exceed_payment_amount(self):
        invoice = self.create_invoice()
        due = invoice.due_dates.get()

        payment = self.create_payment("50.00")

        with self.assertRaises(ValidationError):
            add_payment_allocation(
                payment,
                due,
                Decimal("60.00"),
            )

        self.assertEqual(
            payment.allocations.count(),
            0,
        )

    def test_two_draft_allocations_cannot_overallocate_due_date(self):
        invoice = self.create_invoice()
        due = invoice.due_dates.get()

        payment_one = self.create_payment("70.00")
        payment_two = self.create_payment("70.00")

        add_payment_allocation(
            payment_one,
            due,
            Decimal("70.00"),
        )

        with self.assertRaises(ValidationError):
            add_payment_allocation(
                payment_two,
                due,
                Decimal("60.00"),
            )

        self.assertEqual(
            get_due_date_available_amount(due),
            Decimal("51.00"),
        )

    # ========================================================
    # 6. SEGURIDAD ENTRE EMPRESAS Y CLIENTES
    # ========================================================

    def test_payment_cannot_be_allocated_to_another_company_invoice(self):
        other_company = Company.objects.create(
            name="Empresa externa",
            currency="EUR",
        )

        other_customer = Contact.objects.create(
            company=other_company,
            code="CLI-EXT-001",
            contact_type=Contact.CUSTOMER,
            name="Cliente externo",
        )

        other_invoice = self.create_external_invoice(
            other_company,
            other_customer,
        )

        other_due = other_invoice.due_dates.get()
        payment = self.create_payment("121.00")

        with self.assertRaises(ValidationError):
            add_payment_allocation(
                payment,
                other_due,
                Decimal("10.00"),
            )

        self.assertFalse(payment.allocations.exists())

    def test_payment_cannot_be_allocated_to_another_customer(self):
        other_customer = Contact.objects.create(
            company=self.company,
            code="CLI-COB-002",
            contact_type=Contact.CUSTOMER,
            name="Otro cliente",
        )

        other_invoice = create_sales_document(
            company=self.company,
            customer=other_customer,
            document_type="invoice",
            document_date=self.document_date,
        )

        add_sales_line(
            document=other_invoice,
            product=self.product,
            quantity=Decimal("1"),
        )

        other_invoice.__class__.objects.filter(
            pk=other_invoice.pk
        ).update(status="issued")

        other_invoice.refresh_from_db()

        post_sales_invoice(
            self.company,
            other_invoice,
        )

        other_invoice.refresh_from_db()
        other_due = other_invoice.due_dates.get()

        payment = self.create_payment("121.00")

        with self.assertRaises(ValidationError):
            add_payment_allocation(
                payment,
                other_due,
                Decimal("10.00"),
            )

        self.assertFalse(payment.allocations.exists())

    # ========================================================
    # 7. MODIFICACIÓN Y ELIMINACIÓN DE ASIGNACIONES
    # ========================================================

    def test_draft_allocation_can_be_updated(self):
        invoice = self.create_invoice()
        due = invoice.due_dates.get()

        payment = self.create_payment("100.00")

        allocation = add_payment_allocation(
            payment,
            due,
            Decimal("40.00"),
        )

        updated = update_payment_allocation(
            allocation,
            Decimal("60.00"),
        )

        self.assertEqual(
            updated.amount,
            Decimal("60.00"),
        )

        self.assertEqual(
            get_payment_unallocated_amount(payment),
            Decimal("40.00"),
        )

    def test_draft_allocation_can_be_removed(self):
        invoice = self.create_invoice()
        due = invoice.due_dates.get()

        payment = self.create_payment("100.00")

        allocation = add_payment_allocation(
            payment,
            due,
            Decimal("40.00"),
        )

        remove_payment_allocation(allocation)

        self.assertFalse(
            payment.allocations.exists()
        )

        self.assertEqual(
            get_payment_unallocated_amount(payment),
            Decimal("100.00"),
        )

    # ========================================================
    # 8. CONSULTA DE VENCIMIENTOS PENDIENTES
    # ========================================================

    def test_customer_unpaid_due_dates_returns_posted_invoice_due_dates(self):
        invoice = self.create_invoice()

        result = get_customer_unpaid_due_dates(
            self.company,
            self.customer,
        )

        self.assertEqual(len(result), 1)
        self.assertEqual(
            result[0]["due_date"],
            invoice.due_dates.get(),
        )
        self.assertEqual(
            result[0]["available_amount"],
            Decimal("121.00"),
        )

    def test_unposted_invoice_is_not_available_for_collection(self):
        invoice = create_sales_document(
            company=self.company,
            customer=self.customer,
            document_type="invoice",
            document_date=self.document_date,
        )

        add_sales_line(
            document=invoice,
            product=self.product,
            quantity=Decimal("1"),
        )

        result = get_customer_unpaid_due_dates(
            self.company,
            self.customer,
        )

        self.assertEqual(result, [])

    # ========================================================
    # 9. APLICACIÓN POSTERIOR DE ANTICIPOS
    # ========================================================

    def test_apply_advance_creates_accounting_entry_and_updates_balances(self):
        # Crear y contabilizar un anticipo de 100 euros.
        payment = self.create_payment("100.00")
        payment = post_sales_payment(payment)

        payment.refresh_from_db()

        self.assertEqual(payment.status, "posted")
        self.assertEqual(
            get_payment_unallocated_amount(payment),
            Decimal("100.00"),
        )

        # Crear una factura contabilizada de 121 euros.
        invoice = self.create_invoice()
        due = invoice.due_dates.get()

        # Aplicar 54,45 euros del anticipo.
        allocation = apply_sales_payment_advance(
            payment=payment,
            due_date=due,
            amount=Decimal("54.45"),
        )

        payment.refresh_from_db()
        due.refresh_from_db()
        allocation.refresh_from_db()

        entry = allocation.application_entry

        # Comprobar la asignación.
        self.assertEqual(allocation.amount, Decimal("54.45"))
        self.assertEqual(allocation.payment, payment)
        self.assertEqual(allocation.due_date, due)

        # Comprobar el asiento contable.
        self.assertIsNotNone(entry)
        self.assertTrue(entry.posted)
        self.assertEqual(entry.journal_record.code, "GEN")
        self.assertEqual(
            entry.source_type,
            "sales_payment_advance",
        )
        self.assertEqual(
            entry.external_reference,
            f"Cobro {payment.number} | Vencimiento {due.pk}",
        )

        # Comprobar las líneas contables.
        lines = list(
            entry.lines.select_related("account").order_by("id")
        )

        self.assertEqual(len(lines), 2)

        advance_line = next(
            line for line in lines
            if line.account.code == "438"
        )

        customer_line = next(
            line for line in lines
            if line.account.code == "4300"
        )

        self.assertEqual(
            advance_line.debit,
            Decimal("54.45"),
        )
        self.assertEqual(
            advance_line.credit,
            Decimal("0.00"),
        )

        self.assertEqual(
            customer_line.debit,
            Decimal("0.00"),
        )
        self.assertEqual(
            customer_line.credit,
            Decimal("54.45"),
        )

        self.assertEqual(
            advance_line.contact,
            self.customer,
        )
        self.assertEqual(
            customer_line.contact,
            self.customer,
        )

        self.assertEqual(
            entry.total_debit,
            Decimal("54.45"),
        )
        self.assertEqual(
            entry.total_credit,
            Decimal("54.45"),
        )

        # Comprobar el vencimiento.
        self.assertEqual(
            due.amount_paid,
            Decimal("54.45"),
        )

        self.assertEqual(
            get_due_date_available_amount(due),
            Decimal("66.55"),
        )

        # Comprobar el anticipo restante.
        self.assertEqual(
            get_payment_unallocated_amount(payment),
            Decimal("45.55"),
        )

    def test_advance_application_cannot_exceed_available_advance(self):
        payment = self.create_payment("100.00")
        payment = post_sales_payment(payment)

        invoice = self.create_invoice()
        due = invoice.due_dates.get()

        with self.assertRaises(ValidationError):
            apply_sales_payment_advance(
                payment=payment,
                due_date=due,
                amount=Decimal("100.01"),
            )

        payment.refresh_from_db()
        due.refresh_from_db()

        self.assertEqual(
            get_payment_unallocated_amount(payment),
            Decimal("100.00"),
        )

        self.assertEqual(
            due.amount_paid,
            Decimal("0.00"),
        )

        self.assertFalse(
            payment.allocations.exists()
        )

    def test_advance_cannot_be_applied_twice_to_same_due_date(self):
        payment = self.create_payment("100.00")
        payment = post_sales_payment(payment)

        invoice = self.create_invoice()
        due = invoice.due_dates.get()

        apply_sales_payment_advance(
            payment=payment,
            due_date=due,
            amount=Decimal("40.00"),
        )

        with self.assertRaises(ValidationError):
            apply_sales_payment_advance(
                payment=payment,
                due_date=due,
                amount=Decimal("10.00"),
            )

        payment.refresh_from_db()
        due.refresh_from_db()

        self.assertEqual(
            get_payment_unallocated_amount(payment),
            Decimal("60.00"),
        )

        self.assertEqual(
            due.amount_paid,
            Decimal("40.00"),
        )

        self.assertEqual(
            payment.allocations.count(),
            1,
        )
