
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.accounts.models import Company
from apps.contacts.models import Contact
from apps.catalog.models import Product
from apps.purchases.models import PurchaseDocument, PurchaseLine
from apps.purchases.services import (
    add_purchase_line,
    convert_purchase_document,
    create_purchase_document,
    get_purchase_line_pending_quantity,
    get_purchase_line_reserved_quantity,
    set_purchase_document_status,
)


class PurchaseServiceTestCase(TestCase):
    """
    Pruebas funcionales de los servicios del módulo de Compras.

    Todos los datos se crean en la base temporal de pruebas.
    """

    def setUp(self):
        self.document_date = date(2026, 12, 3)

        self.company = Company.objects.create(
            name="Empresa de pruebas de Compras",
        )

        self.supplier = Contact.objects.create(
            company=self.company,
            code="PROV-TEST-001",
            contact_type=Contact.SUPPLIER,
            name="Proveedor de pruebas",
            legal_name="Proveedor de pruebas S.L.",
            tax_id="B12345678",
            payment_term_days=30,
        )

        self.product = Product.objects.create(
            company=self.company,
            sku="PROD-TEST-001",
            name="Producto de pruebas",
            unit="ud",
            purchase_price=Decimal("10.0000"),
            purchase_vat_rate=Decimal("21.00"),
            discount_percent=Decimal("0.00"),
        )

    # ========================================================
    # AUXILIARES DE PRUEBA
    # ========================================================

    def create_document(self, document_type):
        return create_purchase_document(
            company=self.company,
            supplier=self.supplier,
            document_type=document_type,
            document_date=self.document_date,
        )

    def add_product_line(self, document, quantity):
        return add_purchase_line(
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

    def create_confirmed_order(self, quantity="10"):
        """
        Crea un presupuesto enviado y lo convierte en pedido confirmado.
        """
        quote, quote_line = self.create_quote_with_line(quantity)

        set_purchase_document_status(quote, "sent")

        order = convert_purchase_document(
            source_document=quote,
            lines={
                quote_line.pk: Decimal(str(quantity)),
            },
        )

        set_purchase_document_status(order, "confirmed")

        order.refresh_from_db()

        return order, order.lines.get()

    def create_received_order(self, order_quantity="10", receipt_quantity="10"):
        """
        Crea un pedido confirmado y una recepción recibida.
        """
        order, order_line = self.create_confirmed_order(order_quantity)

        receipt = convert_purchase_document(
            source_document=order,
            target_type="receipt",
            lines={
                order_line.pk: Decimal(str(receipt_quantity)),
            },
        )

        set_purchase_document_status(receipt, "received")

        receipt.refresh_from_db()

        return order, order_line, receipt, receipt.lines.get()

    # ========================================================
    # 1. CREACIÓN DE DOCUMENTOS
    # ========================================================

    def test_create_purchase_quote(self):
        quote = self.create_document("quote")

        self.assertEqual(quote.document_type, "quote")
        self.assertEqual(quote.status, "draft")
        self.assertEqual(quote.company, self.company)
        self.assertEqual(quote.supplier, self.supplier)
        self.assertTrue(quote.number)

    def test_create_purchase_line_and_calculate_totals(self):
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

    def test_create_document_with_foreign_company_supplier_fails(self):
        other_company = Company.objects.create(
            name="Otra empresa de pruebas",
        )

        other_supplier = Contact.objects.create(
            company=other_company,
            code="PROV-OTHER-001",
            contact_type=Contact.SUPPLIER,
            name="Proveedor de otra empresa",
        )

        with self.assertRaises(ValidationError):
            create_purchase_document(
                company=self.company,
                supplier=other_supplier,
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
            add_purchase_line(
                document=quote,
                product=other_product,
                quantity=Decimal("1"),
            )

    # ========================================================
    # 2. CONVERSIONES PARCIALES
    # ========================================================

    def test_quote_can_generate_multiple_partial_orders(self):
        quote, quote_line = self.create_quote_with_line("10")

        set_purchase_document_status(quote, "sent")

        order_1 = convert_purchase_document(
            source_document=quote,
            lines={
                quote_line.pk: Decimal("4"),
            },
        )

        order_2 = convert_purchase_document(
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
            get_purchase_line_reserved_quantity(quote_line),
            Decimal("7"),
        )

        self.assertEqual(
            get_purchase_line_pending_quantity(quote_line),
            Decimal("3"),
        )

    def test_conversion_cannot_exceed_available_quantity(self):
        quote, quote_line = self.create_quote_with_line("10")

        set_purchase_document_status(quote, "sent")

        convert_purchase_document(
            source_document=quote,
            lines={
                quote_line.pk: Decimal("7"),
            },
        )

        with self.assertRaises(ValidationError):
            convert_purchase_document(
                source_document=quote,
                lines={
                    quote_line.pk: Decimal("4"),
                },
            )

        self.assertEqual(
            get_purchase_line_pending_quantity(quote_line),
            Decimal("3"),
        )

    def test_conversion_without_lines_uses_all_pending_quantities(self):
        quote, quote_line = self.create_quote_with_line("10")

        set_purchase_document_status(quote, "sent")

        first_order = convert_purchase_document(
            source_document=quote,
            lines={
                quote_line.pk: Decimal("4"),
            },
        )

        second_order = convert_purchase_document(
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
            get_purchase_line_pending_quantity(quote_line),
            Decimal("0"),
        )

    def test_conversion_without_pending_quantity_fails(self):
        quote, quote_line = self.create_quote_with_line("5")

        set_purchase_document_status(quote, "sent")

        convert_purchase_document(
            source_document=quote,
            lines={
                quote_line.pk: Decimal("5"),
            },
        )

        with self.assertRaises(ValidationError):
            convert_purchase_document(
                source_document=quote,
            )

    # ========================================================
    # 3. RESERVAS Y ANULACIONES
    # ========================================================

    def test_draft_order_reserves_quantity(self):
        quote, quote_line = self.create_quote_with_line("10")

        set_purchase_document_status(quote, "sent")

        order = convert_purchase_document(
            source_document=quote,
            lines={
                quote_line.pk: Decimal("4"),
            },
        )

        self.assertEqual(order.status, "draft")

        self.assertEqual(
            get_purchase_line_reserved_quantity(quote_line),
            Decimal("4"),
        )

        self.assertEqual(
            get_purchase_line_pending_quantity(quote_line),
            Decimal("6"),
        )

    def test_cancelling_order_releases_reserved_quantity(self):
        quote, quote_line = self.create_quote_with_line("10")

        set_purchase_document_status(quote, "sent")

        order = convert_purchase_document(
            source_document=quote,
            lines={
                quote_line.pk: Decimal("4"),
            },
        )

        set_purchase_document_status(order, "cancelled")

        self.assertEqual(
            get_purchase_line_reserved_quantity(quote_line),
            Decimal("0"),
        )

        self.assertEqual(
            get_purchase_line_pending_quantity(quote_line),
            Decimal("10"),
        )

    def test_quote_cannot_be_cancelled_with_active_orders(self):
        quote, quote_line = self.create_quote_with_line("10")

        set_purchase_document_status(quote, "sent")

        convert_purchase_document(
            source_document=quote,
            lines={
                quote_line.pk: Decimal("4"),
            },
        )

        with self.assertRaises(ValidationError):
            set_purchase_document_status(quote, "cancelled")

    def test_cancelled_order_does_not_reserve_quantity(self):
        quote, quote_line = self.create_quote_with_line("10")

        set_purchase_document_status(quote, "sent")

        order = convert_purchase_document(
            source_document=quote,
            lines={
                quote_line.pk: Decimal("4"),
            },
        )

        set_purchase_document_status(order, "cancelled")

        new_order = convert_purchase_document(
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
    # 5. CICLO COMPLETO DE COMPRAS
    # ========================================================

    def test_partial_conversion_through_full_purchase_cycle(self):
        # PRESUPUESTO
        quote, quote_line = self.create_quote_with_line("10")

        quote = set_purchase_document_status(quote, "sent")

        quote.refresh_from_db()

        # PEDIDO
        order = convert_purchase_document(
            source_document=quote,
            lines={
                quote_line.pk: Decimal("10"),
            },
        )

        order_line = order.lines.get()

        order = set_purchase_document_status(order, "confirmed")
        order.refresh_from_db()

        self.assertEqual(order.document_type, "order")
        self.assertEqual(order.status, "confirmed")

        # RECEPCIONES PARCIALES
        receipt_1 = convert_purchase_document(
            source_document=order,
            target_type="receipt",
            lines={
                order_line.pk: Decimal("4"),
            },
        )

        receipt_2 = convert_purchase_document(
            source_document=order,
            target_type="receipt",
            lines={
                order_line.pk: Decimal("6"),
            },
        )

        receipt_1_line = receipt_1.lines.get()
        receipt_2_line = receipt_2.lines.get()

        self.assertEqual(receipt_1_line.quantity, Decimal("4"))
        self.assertEqual(receipt_2_line.quantity, Decimal("6"))

        set_purchase_document_status(receipt_1, "received")
        set_purchase_document_status(receipt_2, "received")

        receipt_1.refresh_from_db()
        receipt_2.refresh_from_db()

        # FACTURAS PARCIALES DESDE LA PRIMERA RECEPCIÓN
        bill_1 = convert_purchase_document(
            source_document=receipt_1,
            target_type="bill",
            lines={
                receipt_1_line.pk: Decimal("2"),
            },
        )

        bill_2 = convert_purchase_document(
            source_document=receipt_1,
            target_type="bill",
            lines={
                receipt_1_line.pk: Decimal("2"),
            },
        )

        bill_1_line = bill_1.lines.get()
        bill_2_line = bill_2.lines.get()

        self.assertEqual(bill_1.document_type, "bill")
        self.assertEqual(bill_2.document_type, "bill")

        self.assertEqual(bill_1_line.quantity, Decimal("2"))
        self.assertEqual(bill_2_line.quantity, Decimal("2"))

        self.assertEqual(bill_1_line.source_line, receipt_1_line)
        self.assertEqual(bill_2_line.source_line, receipt_1_line)

        self.assertEqual(
            get_purchase_line_reserved_quantity(
                receipt_1_line,
                target_type="bill",
            ),
            Decimal("4"),
        )

        self.assertEqual(
            get_purchase_line_pending_quantity(
                receipt_1_line,
                target_type="bill",
            ),
            Decimal("0"),
        )

        self.assertEqual(
            get_purchase_line_pending_quantity(
                receipt_2_line,
                target_type="bill",
            ),
            Decimal("6"),
        )

    # ========================================================
    # 6. NUEVO FLUJO: RECEPCIONES PARCIALES DESDE PEDIDO
    # ========================================================

    def test_order_can_generate_multiple_partial_receipts(self):
        order, order_line = self.create_confirmed_order("10")

        receipt_1 = convert_purchase_document(
            source_document=order,
            target_type="receipt",
            lines={
                order_line.pk: Decimal("4"),
            },
        )

        receipt_2 = convert_purchase_document(
            source_document=order,
            target_type="receipt",
            lines={
                order_line.pk: Decimal("3"),
            },
        )

        self.assertEqual(receipt_1.document_type, "receipt")
        self.assertEqual(receipt_2.document_type, "receipt")

        self.assertEqual(receipt_1.lines.get().quantity, Decimal("4"))
        self.assertEqual(receipt_2.lines.get().quantity, Decimal("3"))

        self.assertEqual(receipt_1.source_document, order)
        self.assertEqual(receipt_2.source_document, order)

        self.assertEqual(
            get_purchase_line_reserved_quantity(
                order_line,
                target_type="receipt",
            ),
            Decimal("7"),
        )

        self.assertEqual(
            get_purchase_line_pending_quantity(
                order_line,
                target_type="receipt",
            ),
            Decimal("3"),
        )

    def test_order_cannot_receive_more_than_ordered_quantity(self):
        order, order_line = self.create_confirmed_order("10")

        convert_purchase_document(
            source_document=order,
            target_type="receipt",
            lines={
                order_line.pk: Decimal("7"),
            },
        )

        with self.assertRaises(ValidationError):
            convert_purchase_document(
                source_document=order,
                target_type="receipt",
                lines={
                    order_line.pk: Decimal("4"),
                },
            )

    # ========================================================
    # 7. NUEVO FLUJO: FACTURA DIRECTA DESDE PEDIDO
    # ========================================================

    def test_order_can_generate_direct_purchase_bill(self):
        order, order_line = self.create_confirmed_order("10")

        bill = convert_purchase_document(
            source_document=order,
            target_type="bill",
            lines={
                order_line.pk: Decimal("4"),
            },
        )

        bill_line = bill.lines.get()

        self.assertEqual(bill.document_type, "bill")
        self.assertEqual(bill.source_document, order)
        self.assertEqual(bill_line.source_line, order_line)
        self.assertEqual(bill_line.quantity, Decimal("4"))

        self.assertEqual(
            get_purchase_line_reserved_quantity(
                order_line,
                target_type="bill",
            ),
            Decimal("4"),
        )

        self.assertEqual(
            get_purchase_line_pending_quantity(
                order_line,
                target_type="bill",
            ),
            Decimal("6"),
        )

    def test_order_can_generate_multiple_partial_direct_bills(self):
        order, order_line = self.create_confirmed_order("10")

        bill_1 = convert_purchase_document(
            source_document=order,
            target_type="bill",
            lines={
                order_line.pk: Decimal("3"),
            },
        )

        bill_2 = convert_purchase_document(
            source_document=order,
            target_type="bill",
            lines={
                order_line.pk: Decimal("2"),
            },
        )

        self.assertEqual(bill_1.lines.get().quantity, Decimal("3"))
        self.assertEqual(bill_2.lines.get().quantity, Decimal("2"))

        self.assertEqual(
            get_purchase_line_pending_quantity(
                order_line,
                target_type="bill",
            ),
            Decimal("5"),
        )

    def test_order_cannot_be_directly_invoiced_twice_over_available_quantity(self):
        order, order_line = self.create_confirmed_order("10")

        convert_purchase_document(
            source_document=order,
            target_type="bill",
            lines={
                order_line.pk: Decimal("7"),
            },
        )

        with self.assertRaises(ValidationError):
            convert_purchase_document(
                source_document=order,
                target_type="bill",
                lines={
                    order_line.pk: Decimal("4"),
                },
            )

        self.assertEqual(
            get_purchase_line_pending_quantity(
                order_line,
                target_type="bill",
            ),
            Decimal("3"),
        )

    # ========================================================
    # 8. NUEVO FLUJO: FACTURACIÓN COMBINADA
    # ========================================================

    def test_order_can_be_invoiced_directly_and_through_receipt(self):
        """
        Pedido de 10 unidades:
        - Se reciben 6.
        - Se facturan 2 directamente desde el pedido.
        - Se facturan 4 desde la recepción.

        Resultado:
        - 6 unidades recibidas.
        - 6 unidades facturadas.
        - 4 unidades pendientes de recibir.
        - 4 unidades pendientes de facturar.
        """
        order, order_line = self.create_confirmed_order("10")

        receipt = convert_purchase_document(
            source_document=order,
            target_type="receipt",
            lines={
                order_line.pk: Decimal("6"),
            },
        )

        set_purchase_document_status(receipt, "received")

        receipt.refresh_from_db()
        receipt_line = receipt.lines.get()

        direct_bill = convert_purchase_document(
            source_document=order,
            target_type="bill",
            lines={
                order_line.pk: Decimal("2"),
            },
        )

        receipt_bill = convert_purchase_document(
            source_document=receipt,
            target_type="bill",
            lines={
                receipt_line.pk: Decimal("4"),
            },
        )

        direct_bill_line = direct_bill.lines.get()
        receipt_bill_line = receipt_bill.lines.get()

        self.assertEqual(direct_bill.source_document, order)
        self.assertEqual(receipt_bill.source_document, receipt)

        self.assertEqual(direct_bill_line.source_line, order_line)
        self.assertEqual(receipt_bill_line.source_line, receipt_line)

        self.assertEqual(direct_bill_line.quantity, Decimal("2"))
        self.assertEqual(receipt_bill_line.quantity, Decimal("4"))

        # Pendiente de recibir: solo se descuentan las recepciones.
        self.assertEqual(
            get_purchase_line_pending_quantity(
                order_line,
                target_type="receipt",
            ),
            Decimal("4"),
        )

        # Pendiente de facturar: se descuentan facturas directas
        # y facturas procedentes de recepciones.
        self.assertEqual(
            get_purchase_line_reserved_quantity(
                order_line,
                target_type="bill",
            ),
            Decimal("6"),
        )

        self.assertEqual(
            get_purchase_line_pending_quantity(
                order_line,
                target_type="bill",
            ),
            Decimal("4"),
        )

    def test_combined_billing_cannot_exceed_order_quantity(self):
        order, order_line = self.create_confirmed_order("10")

        receipt = convert_purchase_document(
            source_document=order,
            target_type="receipt",
            lines={
                order_line.pk: Decimal("6"),
            },
        )

        set_purchase_document_status(receipt, "received")

        receipt.refresh_from_db()
        receipt_line = receipt.lines.get()

        convert_purchase_document(
            source_document=order,
            target_type="bill",
            lines={
                order_line.pk: Decimal("4"),
            },
        )

        convert_purchase_document(
            source_document=receipt,
            target_type="bill",
            lines={
                receipt_line.pk: Decimal("4"),
            },
        )

        # Ya se han facturado 8 unidades entre ambas vías.
        # No deben poder facturarse otras 3.
        with self.assertRaises(ValidationError):
            convert_purchase_document(
                source_document=order,
                target_type="bill",
                lines={
                    order_line.pk: Decimal("3"),
                },
            )

        self.assertEqual(
            get_purchase_line_pending_quantity(
                order_line,
                target_type="bill",
            ),
            Decimal("2"),
        )

    # ========================================================
    # 9. NUEVO FLUJO: ANULACIONES Y LIBERACIÓN DE CANTIDADES
    # ========================================================

    def test_cancelling_receipt_releases_order_receipt_quantity(self):
        order, order_line = self.create_confirmed_order("10")

        receipt = convert_purchase_document(
            source_document=order,
            target_type="receipt",
            lines={
                order_line.pk: Decimal("4"),
            },
        )

        set_purchase_document_status(receipt, "cancelled")

        self.assertEqual(
            get_purchase_line_reserved_quantity(
                order_line,
                target_type="receipt",
            ),
            Decimal("0"),
        )

        self.assertEqual(
            get_purchase_line_pending_quantity(
                order_line,
                target_type="receipt",
            ),
            Decimal("10"),
        )

    def test_cancelling_unposted_bill_releases_direct_invoice_quantity(self):
        order, order_line = self.create_confirmed_order("10")

        bill = convert_purchase_document(
            source_document=order,
            target_type="bill",
            lines={
                order_line.pk: Decimal("4"),
            },
        )

        set_purchase_document_status(bill, "cancelled")

        self.assertEqual(
            get_purchase_line_reserved_quantity(
                order_line,
                target_type="bill",
            ),
            Decimal("0"),
        )

        self.assertEqual(
            get_purchase_line_pending_quantity(
                order_line,
                target_type="bill",
            ),
            Decimal("10"),
        )

    def test_cancelling_unposted_receipt_bill_releases_invoice_quantity(self):
        order, order_line, receipt, receipt_line = self.create_received_order(
            order_quantity="10",
            receipt_quantity="6",
        )

        bill = convert_purchase_document(
            source_document=receipt,
            target_type="bill",
            lines={
                receipt_line.pk: Decimal("4"),
            },
        )

        set_purchase_document_status(bill, "cancelled")

        self.assertEqual(
            get_purchase_line_reserved_quantity(
                receipt_line,
                target_type="bill",
            ),
            Decimal("0"),
        )

        self.assertEqual(
            get_purchase_line_pending_quantity(
                receipt_line,
                target_type="bill",
            ),
            Decimal("6"),
        )

        self.assertEqual(
            get_purchase_line_pending_quantity(
                order_line,
                target_type="bill",
            ),
            Decimal("10"),
        )

    def test_receipt_with_active_bill_cannot_be_cancelled(self):
        order, order_line, receipt, receipt_line = self.create_received_order(
            order_quantity="10",
            receipt_quantity="6",
        )

        convert_purchase_document(
            source_document=receipt,
            target_type="bill",
            lines={
                receipt_line.pk: Decimal("3"),
            },
        )

        with self.assertRaises(ValidationError):
            set_purchase_document_status(receipt, "cancelled")

    # ========================================================
    # 10. BLOQUEO DE ANULACIÓN DE PEDIDOS
    # ========================================================

    def test_order_with_active_receipt_cannot_be_cancelled(self):
        order, order_line = self.create_confirmed_order("10")

        convert_purchase_document(
            source_document=order,
            target_type="receipt",
            lines={
                order_line.pk: Decimal("4"),
            },
        )

        with self.assertRaises(ValidationError):
            set_purchase_document_status(order, "cancelled")

    def test_order_with_active_direct_bill_cannot_be_cancelled(self):
        order, order_line = self.create_confirmed_order("10")

        convert_purchase_document(
            source_document=order,
            target_type="bill",
            lines={
                order_line.pk: Decimal("4"),
            },
        )

        with self.assertRaises(ValidationError):
            set_purchase_document_status(order, "cancelled")

    def test_order_with_active_bill_from_receipt_cannot_be_cancelled(self):
        order, order_line, receipt, receipt_line = self.create_received_order(
            order_quantity="10",
            receipt_quantity="6",
        )

        convert_purchase_document(
            source_document=receipt,
            target_type="bill",
            lines={
                receipt_line.pk: Decimal("3"),
            },
        )

        with self.assertRaises(ValidationError):
            set_purchase_document_status(order, "cancelled")

    # ========================================================
    # 11. PROTECCIÓN DE FACTURAS CONTABILIZADAS
    # ========================================================

    def test_posted_bill_cannot_be_cancelled_directly(self):
        bill = self.create_document("bill")

        self.add_product_line(
            bill,
            "1",
        )

        # Simulamos una factura contabilizada.
        PurchaseDocument.objects.filter(
            pk=bill.pk
        ).update(status="posted")

        bill.refresh_from_db()

        with self.assertRaises(ValidationError):
            set_purchase_document_status(
                bill,
                "cancelled",
            )

        bill.refresh_from_db()

        self.assertEqual(bill.status, "posted")

    def test_draft_bill_can_be_cancelled(self):
        bill = self.create_document("bill")

        self.add_product_line(
            bill,
            "1",
        )

        set_purchase_document_status(
            bill,
            "cancelled",
        )

        bill.refresh_from_db()

        self.assertEqual(bill.status, "cancelled")
