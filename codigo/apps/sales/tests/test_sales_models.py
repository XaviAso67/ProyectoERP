
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.accounts.models import Company
from apps.contacts.models import Contact
from apps.catalog.models import Product
from apps.sales.models import SalesDocument, SalesLine
from apps.sales.services import (
    add_sales_line,
    convert_sales_document,
    create_sales_document,
    get_sales_line_pending_quantity,
    get_sales_line_reserved_quantity,
    set_sales_document_status,
)


class SalesServiceTestCase(TestCase):
    """
    Pruebas funcionales de los servicios del módulo de Ventas.

    Todos los datos se crean en la base temporal de pruebas.
    """

    def setUp(self):
        self.document_date = date(2026, 12, 3)

        self.company = Company.objects.create(
            name="Empresa de pruebas de Ventas",
        )

        self.customer = Contact.objects.create(
            company=self.company,
            code="CLI-TEST-001",
            contact_type=Contact.CUSTOMER,
            name="Cliente de pruebas",
            legal_name="Cliente de pruebas S.L.",
            tax_id="B12345678",
            payment_term_days=30,
        )

        self.product = Product.objects.create(
            company=self.company,
            sku="PROD-VENTAS-001",
            name="Producto de pruebas",
            unit="ud",
            sale_price=Decimal("10.0000"),
            sale_vat_rate=Decimal("21.00"),
            discount_percent=Decimal("0.00"),
        )

    # ========================================================
    # AUXILIARES DE PRUEBA
    # ========================================================

    def create_document(self, document_type):
        return create_sales_document(
            company=self.company,
            customer=self.customer,
            document_type=document_type,
            document_date=self.document_date,
        )

    def add_product_line(self, document, quantity):
        return add_sales_line(
            document=document,
            product=self.product,
            quantity=Decimal(str(quantity)),
        )

    def create_quote_with_line(self, quantity="10"):
        quote = self.create_document("quote")

        line = self.add_product_line(
            quote,
            quantity,
        )

        return quote, line

    # ========================================================
    # 1. CREACIÓN DE DOCUMENTOS
    # ========================================================

    def test_create_sales_quote(self):
        quote = self.create_document("quote")

        self.assertEqual(quote.document_type, "quote")
        self.assertEqual(quote.status, "draft")
        self.assertEqual(quote.company, self.company)
        self.assertEqual(quote.customer, self.customer)
        self.assertTrue(quote.number)

    def test_create_sales_line_and_calculate_totals(self):
        quote = self.create_document("quote")

        line = self.add_product_line(
            quote,
            "10",
        )

        quote.refresh_from_db()
        line.refresh_from_db()

        self.assertEqual(line.quantity, Decimal("10"))
        self.assertEqual(line.unit_price, Decimal("10.0000"))
        self.assertEqual(line.net_total, Decimal("100.00"))
        self.assertEqual(line.tax_total, Decimal("21.00"))
        self.assertEqual(line.line_total, Decimal("121.00"))

        self.assertEqual(quote.net_total, Decimal("100.00"))
        self.assertEqual(quote.tax_total, Decimal("21.00"))
        self.assertEqual(quote.total, Decimal("121.00"))

    def test_create_document_with_foreign_company_customer_fails(self):
        other_company = Company.objects.create(
            name="Otra empresa de pruebas",
        )

        other_customer = Contact.objects.create(
            company=other_company,
            code="CLI-OTHER-001",
            contact_type=Contact.CUSTOMER,
            name="Cliente de otra empresa",
        )

        with self.assertRaises(ValidationError):
            create_sales_document(
                company=self.company,
                customer=other_customer,
                document_type="quote",
                document_date=self.document_date,
            )

    def test_add_product_from_another_company_fails(self):
        other_company = Company.objects.create(
            name="Empresa de producto externo",
        )

        other_product = Product.objects.create(
            company=other_company,
            sku="PROD-OTHER-001",
            name="Producto de otra empresa",
        )

        quote = self.create_document("quote")

        with self.assertRaises(ValidationError):
            add_sales_line(
                document=quote,
                product=other_product,
                quantity=Decimal("1"),
            )

    # ========================================================
    # 2. CONVERSIONES PARCIALES
    # ========================================================

    def test_quote_can_generate_multiple_partial_orders(self):
        quote, quote_line = self.create_quote_with_line("10")

        quote = set_sales_document_status(quote, "sent")
        quote = set_sales_document_status(quote, "accepted")

        order_1 = convert_sales_document(
            source_document=quote,
            lines={
                quote_line.pk: Decimal("4"),
            },
        )

        order_2 = convert_sales_document(
            source_document=quote,
            lines={
                quote_line.pk: Decimal("3"),
            },
        )

        order_1_line = order_1.lines.get()
        order_2_line = order_2.lines.get()

        self.assertEqual(order_1.document_type, "order")
        self.assertEqual(order_2.document_type, "order")

        self.assertEqual(order_1_line.quantity, Decimal("4"))
        self.assertEqual(order_2_line.quantity, Decimal("3"))

        self.assertEqual(order_1.source_document, quote)
        self.assertEqual(order_2.source_document, quote)

        self.assertEqual(order_1_line.source_line, quote_line)
        self.assertEqual(order_2_line.source_line, quote_line)

        self.assertEqual(
            get_sales_line_reserved_quantity(quote_line),
            Decimal("7"),
        )

        self.assertEqual(
            get_sales_line_pending_quantity(quote_line),
            Decimal("3"),
        )

    def test_conversion_cannot_exceed_available_quantity(self):
        quote, quote_line = self.create_quote_with_line("10")

        set_sales_document_status(quote, "sent")
        set_sales_document_status(quote, "accepted")

        convert_sales_document(
            source_document=quote,
            lines={
                quote_line.pk: Decimal("7"),
            },
        )

        with self.assertRaises(ValidationError):
            convert_sales_document(
                source_document=quote,
                lines={
                    quote_line.pk: Decimal("4"),
                },
            )

        self.assertEqual(
            get_sales_line_pending_quantity(quote_line),
            Decimal("3"),
        )

    def test_conversion_without_lines_uses_all_pending_quantities(self):
        quote, quote_line = self.create_quote_with_line("10")

        set_sales_document_status(quote, "sent")
        set_sales_document_status(quote, "accepted")

        first_order = convert_sales_document(
            source_document=quote,
            lines={
                quote_line.pk: Decimal("4"),
            },
        )

        second_order = convert_sales_document(
            source_document=quote,
        )

        self.assertEqual(
            first_order.lines.get().quantity,
            Decimal("4"),
        )

        self.assertEqual(
            second_order.lines.get().quantity,
            Decimal("6"),
        )

        self.assertEqual(
            get_sales_line_pending_quantity(quote_line),
            Decimal("0"),
        )

    def test_conversion_without_pending_quantity_fails(self):
        quote, quote_line = self.create_quote_with_line("5")

        set_sales_document_status(quote, "sent")
        set_sales_document_status(quote, "accepted")

        convert_sales_document(
            source_document=quote,
            lines={
                quote_line.pk: Decimal("5"),
            },
        )

        with self.assertRaises(ValidationError):
            convert_sales_document(
                source_document=quote,
            )

    # ========================================================
    # 3. RESERVAS Y ANULACIONES
    # ========================================================

    def test_draft_order_reserves_quantity(self):
        quote, quote_line = self.create_quote_with_line("10")

        set_sales_document_status(quote, "sent")
        set_sales_document_status(quote, "accepted")

        order = convert_sales_document(
            source_document=quote,
            lines={
                quote_line.pk: Decimal("4"),
            },
        )

        self.assertEqual(order.status, "draft")

        self.assertEqual(
            get_sales_line_reserved_quantity(quote_line),
            Decimal("4"),
        )

        self.assertEqual(
            get_sales_line_pending_quantity(quote_line),
            Decimal("6"),
        )

    def test_cancelling_order_releases_reserved_quantity(self):
        quote, quote_line = self.create_quote_with_line("10")

        set_sales_document_status(quote, "sent")
        set_sales_document_status(quote, "accepted")

        order = convert_sales_document(
            source_document=quote,
            lines={
                quote_line.pk: Decimal("4"),
            },
        )

        set_sales_document_status(order, "cancelled")

        self.assertEqual(
            get_sales_line_reserved_quantity(quote_line),
            Decimal("0"),
        )

        self.assertEqual(
            get_sales_line_pending_quantity(quote_line),
            Decimal("10"),
        )

    def test_quote_cannot_be_cancelled_with_active_orders(self):
        quote, quote_line = self.create_quote_with_line("10")

        set_sales_document_status(quote, "sent")
        set_sales_document_status(quote, "accepted")

        convert_sales_document(
            source_document=quote,
            lines={
                quote_line.pk: Decimal("4"),
            },
        )

        with self.assertRaises(ValidationError):
            set_sales_document_status(quote, "cancelled")

    def test_cancelled_order_does_not_reserve_quantity(self):
        quote, quote_line = self.create_quote_with_line("10")

        set_sales_document_status(quote, "sent")
        set_sales_document_status(quote, "accepted")

        order = convert_sales_document(
            source_document=quote,
            lines={
                quote_line.pk: Decimal("4"),
            },
        )

        set_sales_document_status(order, "cancelled")

        new_order = convert_sales_document(
            source_document=quote,
            lines={
                quote_line.pk: Decimal("10"),
            },
        )

        self.assertEqual(
            new_order.lines.get().quantity,
            Decimal("10"),
        )

    # ========================================================
    # 4. VALIDACIÓN DE CANTIDADES
    # ========================================================

    def test_quantity_with_four_significant_decimals_fails(self):
        quote = self.create_document("quote")

        with self.assertRaises(ValidationError):
            self.add_product_line(
                quote,
                "2.1234",
            )

    def test_quantity_with_trailing_zero_decimals_is_valid(self):
        quote = self.create_document("quote")

        line = self.add_product_line(
            quote,
            "2.0000",
        )

        self.assertEqual(
            line.quantity,
            Decimal("2.000"),
        )

    def test_zero_quantity_fails(self):
        quote = self.create_document("quote")

        with self.assertRaises(ValidationError):
            self.add_product_line(
                quote,
                "0",
            )

    # ========================================================
    # 5. CICLO COMPLETO DE VENTAS
    # ========================================================

    def test_partial_conversion_through_full_sales_cycle(self):
        # PRESUPUESTO
        quote, quote_line = self.create_quote_with_line("10")

        quote = set_sales_document_status(quote, "sent")
        quote = set_sales_document_status(quote, "accepted")

        quote.refresh_from_db()

        # PEDIDO
        order = convert_sales_document(
            source_document=quote,
            lines={
                quote_line.pk: Decimal("10"),
            },
        )

        order_line = order.lines.get()

        order = set_sales_document_status(order, "confirmed")
        order.refresh_from_db()

        self.assertEqual(order.document_type, "order")
        self.assertEqual(order.status, "confirmed")

        # ALBARANES PARCIALES
        delivery_1 = convert_sales_document(
            source_document=order,
            lines={
                order_line.pk: Decimal("4"),
            },
        )

        delivery_2 = convert_sales_document(
            source_document=order,
            lines={
                order_line.pk: Decimal("6"),
            },
        )

        delivery_1_line = delivery_1.lines.get()
        delivery_2_line = delivery_2.lines.get()

        self.assertEqual(delivery_1_line.quantity, Decimal("4"))
        self.assertEqual(delivery_2_line.quantity, Decimal("6"))

        delivery_1 = set_sales_document_status(
            delivery_1,
            "delivered",
        )

        delivery_2 = set_sales_document_status(
            delivery_2,
            "delivered",
        )

        delivery_1.refresh_from_db()
        delivery_2.refresh_from_db()

        # FACTURAS PARCIALES
        invoice_1 = convert_sales_document(
            source_document=delivery_1,
            lines={
                delivery_1_line.pk: Decimal("2"),
            },
        )

        invoice_2 = convert_sales_document(
            source_document=delivery_1,
            lines={
                delivery_1_line.pk: Decimal("2"),
            },
        )

        invoice_1_line = invoice_1.lines.get()
        invoice_2_line = invoice_2.lines.get()

        self.assertEqual(invoice_1.document_type, "invoice")
        self.assertEqual(invoice_2.document_type, "invoice")

        self.assertEqual(invoice_1_line.quantity, Decimal("2"))
        self.assertEqual(invoice_2_line.quantity, Decimal("2"))

        self.assertEqual(
            invoice_1_line.source_line,
            delivery_1_line,
        )

        self.assertEqual(
            invoice_2_line.source_line,
            delivery_1_line,
        )

        self.assertEqual(
            get_sales_line_reserved_quantity(delivery_1_line),
            Decimal("4"),
        )

        self.assertEqual(
            get_sales_line_pending_quantity(delivery_1_line),
            Decimal("0"),
        )

        self.assertEqual(
            get_sales_line_pending_quantity(delivery_2_line),
            Decimal("6"),
        )

    # ========================================================
    # 6. PROTECCIÓN DE FACTURAS CONTABILIZADAS
    # ========================================================

    def test_posted_invoice_cannot_be_cancelled_directly(self):
        invoice = self.create_document("invoice")

        self.add_product_line(
            invoice,
            "1",
        )

        # Simulamos una factura contabilizada.
        SalesDocument.objects.filter(
            pk=invoice.pk
        ).update(status="posted")

        invoice.refresh_from_db()

        with self.assertRaises(ValidationError):
            set_sales_document_status(
                invoice,
                "cancelled",
            )

        invoice.refresh_from_db()

        self.assertEqual(invoice.status, "posted")

    def test_draft_invoice_can_be_cancelled(self):
        invoice = self.create_document("invoice")

        self.add_product_line(
            invoice,
            "1",
        )

        set_sales_document_status(
            invoice,
            "cancelled",
        )

        invoice.refresh_from_db()

        self.assertEqual(invoice.status, "cancelled")

    # ========================================================
    # 7. NUEVAS PRUEBAS: ANULACIONES Y RESERVAS
    # ========================================================

    def test_cancelling_delivery_releases_order_quantity(self):
        quote, quote_line = self.create_quote_with_line("10")

        set_sales_document_status(quote, "sent")
        set_sales_document_status(quote, "accepted")

        order = convert_sales_document(
            source_document=quote,
            lines={quote_line.pk: Decimal("10")},
        )

        order_line = order.lines.get()
        set_sales_document_status(order, "confirmed")

        delivery = convert_sales_document(
            source_document=order,
            target_type="delivery",
            lines={order_line.pk: Decimal("4")},
        )

        set_sales_document_status(delivery, "cancelled")

        self.assertEqual(
            get_sales_line_pending_quantity(
                order_line,
                target_type="delivery",
            ),
            Decimal("10"),
        )

        new_delivery = convert_sales_document(
            source_document=order,
            target_type="delivery",
            lines={order_line.pk: Decimal("10")},
        )

        self.assertEqual(
            new_delivery.lines.get().quantity,
            Decimal("10"),
        )

    def test_cancelling_direct_invoice_releases_order_quantity(self):
        quote, quote_line = self.create_quote_with_line("10")

        set_sales_document_status(quote, "sent")
        set_sales_document_status(quote, "accepted")

        order = convert_sales_document(
            source_document=quote,
            lines={quote_line.pk: Decimal("10")},
        )

        order_line = order.lines.get()
        set_sales_document_status(order, "confirmed")

        invoice = convert_sales_document(
            source_document=order,
            target_type="invoice",
            lines={order_line.pk: Decimal("4")},
        )

        set_sales_document_status(invoice, "cancelled")

        self.assertEqual(
            get_sales_line_pending_quantity(
                order_line,
                target_type="invoice",
            ),
            Decimal("10"),
        )

        new_invoice = convert_sales_document(
            source_document=order,
            target_type="invoice",
            lines={order_line.pk: Decimal("10")},
        )

        self.assertEqual(
            new_invoice.lines.get().quantity,
            Decimal("10"),
        )

    def test_order_cannot_be_cancelled_with_active_delivery(self):
        quote, quote_line = self.create_quote_with_line("10")

        set_sales_document_status(quote, "sent")
        set_sales_document_status(quote, "accepted")

        order = convert_sales_document(
            source_document=quote,
            lines={quote_line.pk: Decimal("10")},
        )

        order_line = order.lines.get()
        set_sales_document_status(order, "confirmed")

        convert_sales_document(
            source_document=order,
            target_type="delivery",
            lines={order_line.pk: Decimal("4")},
        )

        with self.assertRaises(ValidationError):
            set_sales_document_status(order, "cancelled")

        order.refresh_from_db()
        self.assertEqual(order.status, "confirmed")

    def test_order_cannot_be_cancelled_with_active_direct_invoice(self):
        quote, quote_line = self.create_quote_with_line("10")

        set_sales_document_status(quote, "sent")
        set_sales_document_status(quote, "accepted")

        order = convert_sales_document(
            source_document=quote,
            lines={quote_line.pk: Decimal("10")},
        )

        order_line = order.lines.get()
        set_sales_document_status(order, "confirmed")

        convert_sales_document(
            source_document=order,
            target_type="invoice",
            lines={order_line.pk: Decimal("4")},
        )

        with self.assertRaises(ValidationError):
            set_sales_document_status(order, "cancelled")

        order.refresh_from_db()
        self.assertEqual(order.status, "confirmed")

    def test_direct_and_delivery_invoices_share_order_limit(self):
        quote, quote_line = self.create_quote_with_line("10")

        set_sales_document_status(quote, "sent")
        set_sales_document_status(quote, "accepted")

        order = convert_sales_document(
            source_document=quote,
            lines={quote_line.pk: Decimal("10")},
        )

        order_line = order.lines.get()
        set_sales_document_status(order, "confirmed")

        delivery = convert_sales_document(
            source_document=order,
            target_type="delivery",
            lines={order_line.pk: Decimal("6")},
        )

        delivery_line = delivery.lines.get()
        set_sales_document_status(delivery, "delivered")

        convert_sales_document(
            source_document=order,
            target_type="invoice",
            lines={order_line.pk: Decimal("3")},
        )

        convert_sales_document(
            source_document=delivery,
            target_type="invoice",
            lines={delivery_line.pk: Decimal("6")},
        )

        self.assertEqual(
            get_sales_line_reserved_quantity(
                order_line,
                target_type="invoice",
            ),
            Decimal("9"),
        )

        self.assertEqual(
            get_sales_line_pending_quantity(
                order_line,
                target_type="invoice",
            ),
            Decimal("1"),
        )

        with self.assertRaises(ValidationError):
            convert_sales_document(
                source_document=order,
                target_type="invoice",
                lines={order_line.pk: Decimal("2")},
            )

    def test_posted_invoice_keeps_order_quantity_reserved(self):
        quote, quote_line = self.create_quote_with_line("10")

        set_sales_document_status(quote, "sent")
        set_sales_document_status(quote, "accepted")

        order = convert_sales_document(
            source_document=quote,
            lines={quote_line.pk: Decimal("10")},
        )

        order_line = order.lines.get()
        set_sales_document_status(order, "confirmed")

        invoice = convert_sales_document(
            source_document=order,
            target_type="invoice",
            lines={order_line.pk: Decimal("4")},
        )

        # Simulamos que la factura ya está contabilizada.
        SalesDocument.objects.filter(
            pk=invoice.pk
        ).update(status="posted")

        with self.assertRaises(ValidationError):
            set_sales_document_status(invoice, "cancelled")

        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "posted")

        self.assertEqual(
            get_sales_line_reserved_quantity(
                order_line,
                target_type="invoice",
            ),
            Decimal("4"),
        )

        self.assertEqual(
            get_sales_line_pending_quantity(
                order_line,
                target_type="invoice",
            ),
            Decimal("6"),
        )
