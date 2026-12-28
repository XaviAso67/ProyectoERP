
from copy import deepcopy
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4, A3, LETTER, LEGAL, landscape, portrait
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
    PageBreak,
    KeepTogether,
    HRFlowable,
)


# =====================================================================
# CONFIGURACIÓN PREDETERMINADA
# =====================================================================

DEFAULT_CONFIGURATION = {
    "version": 1,
    "page": {
        "size": "A4",
        "orientation": "portrait",
        "margins": {
            "top": 32,
            "right": 15,
            "bottom": 20,
            "left": 15,
        },
    },
    "colors": {
        "primary": "#263F58",
        "secondary": "#F5F7F9",
        "text": "#252525",
        "muted": "#666666",
        "border": "#B8B8B8",
        "table_header": "#263F58",
        "table_header_text": "#FFFFFF",
    },
    "typography": {
        "family": "Helvetica",
        "size": 9,
        "title_size": 18,
    },
    "logo": {
        "show": True,
        "position": "left",
    },
    "header": {
        "show": True,
    },
    "footer": {
        "show": True,
        "show_page_number": True,
    },
    "table": {
        "show_borders": True,
        "alternate_rows": True,
        "fill_available_space": True,
    },
}


FONT_OPTIONS = {
    "Helvetica": "Helvetica",
    "Times-Roman": "Times-Roman",
    "Courier": "Courier",
}


PAGE_OPTIONS = {
    "A4": A4,
    "A3": A3,
    "LETTER": LETTER,
    "LEGAL": LEGAL,
}


FRAME_PADDING = 12
SAFETY_SPACE = 5


# =====================================================================
# CONFIGURACIÓN DE PLANTILLA
# =====================================================================

def _merge_configuration(configuration):
    """
    Completa las opciones ausentes utilizando la configuración
    predeterminada. Permite conservar plantillas antiguas.
    """

    result = deepcopy(DEFAULT_CONFIGURATION)

    if not isinstance(configuration, dict):
        return result

    for section in (
        "page",
        "colors",
        "typography",
        "logo",
        "header",
        "footer",
        "table",
    ):
        supplied = configuration.get(section)

        if isinstance(supplied, dict):
            result[section].update(supplied)

    margins = result["page"].get("margins")

    if not isinstance(margins, dict):
        margins = {}

    default_margins = DEFAULT_CONFIGURATION["page"]["margins"]

    result["page"]["margins"] = {
        key: _safe_number(margins.get(key), default)
        for key, default in default_margins.items()
    }

    return result


def _safe_number(value, default):
    try:
        number = float(value)
        if not 0 <= number <= 100:
            return default
        return number
    except (TypeError, ValueError):
        return default


def _get_color(configuration, key, default):
    value = configuration["colors"].get(key, default)

    try:
        return colors.HexColor(value)
    except (TypeError, ValueError):
        return colors.HexColor(default)


def _get_page_size(configuration):
    page_config = configuration["page"]

    size_name = str(page_config.get("size", "A4")).upper()
    orientation = str(
        page_config.get("orientation", "portrait")
    ).lower()

    page_size = PAGE_OPTIONS.get(size_name, A4)

    if orientation == "landscape":
        return landscape(page_size)

    return portrait(page_size)


def _get_margins(configuration):
    margins = configuration["page"]["margins"]

    return {
        "left": margins["left"] * mm,
        "right": margins["right"] * mm,
        "top": margins["top"] * mm,
        "bottom": margins["bottom"] * mm,
    }


# =====================================================================
# FORMATOS
# =====================================================================

def _decimal(value):
    if value is None:
        return Decimal("0")

    return Decimal(str(value))


def _format_number(value, decimals=2):
    number = _decimal(value)
    formatted = f"{number:,.{decimals}f}"

    return (
        formatted
        .replace(",", "_")
        .replace(".", ",")
        .replace("_", ".")
    )


def _format_money(value, currency="EUR"):
    return f"{_format_number(value)} {currency}"


def _safe(value):
    if value is None:
        return "—"

    text = escape(str(value).strip())

    if not text:
        return "—"

    return text.replace("\n", "<br/>")


def _format_date(value):
    if not value:
        return "—"

    if hasattr(value, "strftime"):
        return value.strftime("%d/%m/%Y")

    return str(value)


# =====================================================================
# ESTILOS
# =====================================================================

def _get_styles(configuration):
    base = getSampleStyleSheet()

    typography = configuration["typography"]

    font_family = typography.get("family", "Helvetica")

    if font_family not in FONT_OPTIONS:
        font_family = "Helvetica"

    font_bold = {
        "Helvetica": "Helvetica-Bold",
        "Times-Roman": "Times-Bold",
        "Courier": "Courier-Bold",
    }[font_family]

    font_size = _safe_number(typography.get("size"), 9)
    title_size = _safe_number(
        typography.get("title_size"),
        18,
    )

    color_text = _get_color(
        configuration, "text", "#252525"
    )
    color_accent = _get_color(
        configuration, "primary", "#263F58"
    )
    color_header_text = _get_color(
        configuration, "table_header_text", "#FFFFFF"
    )

    return {
        "title": ParagraphStyle(
            "DocumentTitle",
            parent=base["Heading1"],
            fontName=font_bold,
            fontSize=title_size,
            leading=title_size * 1.25,
            textColor=color_accent,
            spaceAfter=5,
        ),
        "normal": ParagraphStyle(
            "DocumentNormal",
            parent=base["Normal"],
            fontName=font_family,
            fontSize=font_size,
            leading=font_size * 1.3,
            textColor=color_text,
        ),
        "bold": ParagraphStyle(
            "DocumentBold",
            parent=base["Normal"],
            fontName=font_bold,
            fontSize=font_size,
            leading=font_size * 1.3,
            textColor=color_text,
        ),
        "table_header": ParagraphStyle(
            "DocumentTableHeader",
            parent=base["Normal"],
            fontName=font_bold,
            fontSize=max(6, font_size - 2),
            leading=max(7, font_size - 1),
            textColor=color_header_text,
            alignment=TA_CENTER,
        ),
        "table": ParagraphStyle(
            "DocumentTable",
            parent=base["Normal"],
            fontName=font_family,
            fontSize=max(6, font_size - 1.3),
            leading=max(7, font_size),
            textColor=color_text,
        ),
        "table_right": ParagraphStyle(
            "DocumentTableRight",
            parent=base["Normal"],
            fontName=font_family,
            fontSize=max(6, font_size - 1.3),
            leading=max(7, font_size),
            textColor=color_text,
            alignment=TA_RIGHT,
        ),
        "carry": ParagraphStyle(
            "DocumentCarry",
            parent=base["Normal"],
            fontName=font_bold,
            fontSize=font_size,
            leading=font_size * 1.35,
            textColor=color_accent,
            alignment=TA_RIGHT,
        ),
        "total_label": ParagraphStyle(
            "DocumentTotalLabel",
            parent=base["Normal"],
            fontName=font_family,
            fontSize=font_size,
            leading=font_size * 1.3,
            textColor=color_text,
        ),
        "total_value": ParagraphStyle(
            "DocumentTotalValue",
            parent=base["Normal"],
            fontName=font_bold,
            fontSize=font_size,
            leading=font_size * 1.3,
            textColor=color_text,
            alignment=TA_RIGHT,
        ),
        "grand_total": ParagraphStyle(
            "DocumentGrandTotal",
            parent=base["Normal"],
            fontName=font_bold,
            fontSize=font_size + 3,
            leading=(font_size + 3) * 1.25,
            textColor=color_header_text,
            alignment=TA_RIGHT,
        ),
    }


# =====================================================================
# DATOS DEL DOCUMENTO
# =====================================================================

def _get_document_title(document, module):
    titles = {
        "sales": {
            "quote": "PRESUPUESTO DE VENTA",
            "order": "PEDIDO DE VENTA",
            "delivery": "ALBARÁN DE VENTA",
            "invoice": "FACTURA DE VENTA",
        },
        "purchases": {
            "quote": "PRESUPUESTO DE COMPRA",
            "order": "PEDIDO DE COMPRA",
            "receipt": "RECEPCIÓN DE COMPRA",
            "bill": "FACTURA DE COMPRA",
        },
    }

    return titles.get(module, {}).get(
        document.document_type,
        "DOCUMENTO",
    )


def _get_contact(document, module):
    return {
        "label": "CLIENTE" if module == "sales" else "PROVEEDOR",
        "name": (
            document.contact_legal_name
            or document.contact_name
            or "Sin nombre"
        ),
        "tax_id": document.contact_tax_id,
        "address": document.contact_address,
        "postal_code": document.contact_postal_code,
        "city": document.contact_city,
        "province": document.contact_province,
        "country": document.contact_country,
        "email": document.contact_email,
        "phone": document.contact_phone,
        "person": document.contact_person_name,
    }


def _build_intro(
    document,
    module,
    styles,
    content_width,
    configuration,
):
    title = _get_document_title(document, module)
    contact = _get_contact(document, module)

    elements = [
        Paragraph(_safe(title), styles["title"]),
        Paragraph(
            f"<b>Número:</b> {_safe(document.number)}"
            f" &nbsp;&nbsp; "
            f"<b>Estado:</b> {_safe(document.get_status_display())}",
            styles["normal"],
        ),
        Spacer(1, 5 * mm),
    ]

    contact_lines = [
        Paragraph(
            f"<b>{contact['label']}</b>",
            styles["bold"],
        ),
        Paragraph(
            _safe(contact["name"]),
            styles["normal"],
        ),
    ]

    if contact["tax_id"]:
        contact_lines.append(
            Paragraph(
                f"NIF/CIF: {_safe(contact['tax_id'])}",
                styles["normal"],
            )
        )

    address_parts = [
        contact["address"],
        contact["postal_code"],
        contact["city"],
        contact["province"],
        contact["country"],
    ]

    address = ", ".join(
        str(part).strip()
        for part in address_parts
        if part
    )

    if address:
        contact_lines.append(
            Paragraph(_safe(address), styles["normal"])
        )

    if contact["email"]:
        contact_lines.append(
            Paragraph(_safe(contact["email"]), styles["normal"])
        )

    if contact["phone"]:
        contact_lines.append(
            Paragraph(
                f"Teléfono: {_safe(contact['phone'])}",
                styles["normal"],
            )
        )

    if contact["person"]:
        contact_lines.append(
            Paragraph(
                f"Persona de contacto: {_safe(contact['person'])}",
                styles["normal"],
            )
        )

    color_light = _get_color(
        configuration, "secondary", "#F5F7F9"
    )
    color_border = _get_color(
        configuration, "border", "#B8B8B8"
    )

    contact_table = Table(
        [[contact_lines]],
        colWidths=[content_width],
    )

    contact_table.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), color_light),
            ("BOX", (0, 0), (-1, -1), 0.6, color_border),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ])
    )

    elements.append(contact_table)
    elements.append(Spacer(1, 4 * mm))

    elements.append(
        Paragraph(
            f"<b>Fecha:</b> {_format_date(document.document_date)}"
            f" &nbsp;&nbsp; "
            f"<b>Vencimiento:</b> {_format_date(document.due_date)}",
            styles["normal"],
        )
    )

    elements.append(
        Paragraph(
            f"<b>Forma de pago:</b> {_safe(document.payment_method)}"
            f" &nbsp;&nbsp; "
            f"<b>Plazo:</b> {_safe(document.payment_term_days)} días",
            styles["normal"],
        )
    )

    if document.external_reference:
        elements.append(
            Paragraph(
                f"<b>Referencia externa:</b> "
                f"{_safe(document.external_reference)}",
                styles["normal"],
            )
        )

    if document.source_document:
        elements.append(
            Paragraph(
                f"<b>Documento de origen:</b> "
                f"{_safe(document.source_document.number)}",
                styles["normal"],
            )
        )

    elements.append(Spacer(1, 5 * mm))

    return elements


# =====================================================================
# TABLA DE LÍNEAS
# =====================================================================

def _get_column_widths(content_width):
    return [
        content_width * 0.31,
        content_width * 0.10,
        content_width * 0.08,
        content_width * 0.13,
        content_width * 0.09,
        content_width * 0.09,
        content_width * 0.20,
    ]


def _build_line_row(line, currency, styles):
    return [
        Paragraph(_safe(line.description), styles["table"]),
        Paragraph(_safe(line.product_sku), styles["table"]),
        Paragraph(
            _format_number(line.quantity, 3),
            styles["table_right"],
        ),
        Paragraph(
            _format_money(line.unit_price, currency),
            styles["table_right"],
        ),
        Paragraph(
            _format_number(line.discount_percent),
            styles["table_right"],
        ),
        Paragraph(
            _format_number(line.vat_rate),
            styles["table_right"],
        ),
        Paragraph(
            _format_money(line.line_total, currency),
            styles["table_right"],
        ),
    ]


def _build_lines_table(
    lines,
    currency,
    styles,
    content_width,
    configuration,
):
    headers = [
        "Descripción",
        "Referencia",
        "Cantidad",
        "Precio",
        "Dto. %",
        "IVA %",
        "Total",
    ]

    data = [[
        Paragraph(label, styles["table_header"])
        for label in headers
    ]]

    for line in lines:
        data.append(
            _build_line_row(line, currency, styles)
        )

    table = Table(
        data,
        colWidths=_get_column_widths(content_width),
        repeatRows=1,
        splitByRow=1,
        hAlign="LEFT",
    )

    color_header = _get_color(
        configuration, "table_header", "#263F58"
    )
    color_border = _get_color(
        configuration, "border", "#B8B8B8"
    )

    table_config = configuration["table"]

    commands = [
        ("BACKGROUND", (0, 0), (-1, 0), color_header),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]

    if table_config.get("show_borders", True):
        commands.append(
            ("GRID", (0, 0), (-1, -1), 0.45, color_border)
        )

    if table_config.get("alternate_rows", True):
        commands.append(
            (
                "ROWBACKGROUNDS",
                (0, 1),
                (-1, -1),
                [
                    colors.white,
                    colors.HexColor("#F8F9FA"),
                ],
            )
        )

    table.setStyle(TableStyle(commands))

    return table


# =====================================================================
# ACUMULADOS Y TOTALES
# =====================================================================

def _build_carry(
    label,
    amount,
    currency,
    styles,
    content_width,
    configuration,
):
    text = (
        f"{label}: "
        f"{_format_money(amount, currency)}"
    )

    table = Table(
        [[Paragraph(text, styles["carry"])]],
        colWidths=[content_width],
    )

    color_accent = _get_color(
        configuration, "primary", "#263F58"
    )

    table.setStyle(
        TableStyle([
            ("LINEABOVE", (0, 0), (-1, -1), 0.8, color_accent),
            ("LINEBELOW", (0, 0), (-1, -1), 0.8, color_accent),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ])
    )

    return table


def _build_totals(
    document,
    currency,
    styles,
    content_width,
    configuration,
):
    rows = [
        [
            Paragraph("Base imponible", styles["total_label"]),
            Paragraph(
                _format_money(document.net_total, currency),
                styles["total_value"],
            ),
        ],
        [
            Paragraph("Descuentos", styles["total_label"]),
            Paragraph(
                _format_money(document.discount_total, currency),
                styles["total_value"],
            ),
        ],
        [
            Paragraph("Impuestos (IVA)", styles["total_label"]),
            Paragraph(
                _format_money(document.tax_total, currency),
                styles["total_value"],
            ),
        ],
    ]

    color_border = _get_color(
        configuration, "border", "#B8B8B8"
    )
    color_accent = _get_color(
        configuration, "primary", "#263F58"
    )

    table = Table(
        rows,
        colWidths=[
            content_width * 0.65,
            content_width * 0.35,
        ],
    )

    table.setStyle(
        TableStyle([
            ("ALIGN", (1, 0), (1, -1), "RIGHT"),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ])
    )

    grand_total = Table(
        [[
            Paragraph(
                "TOTAL DOCUMENTO",
                styles["grand_total"],
            ),
            Paragraph(
                _format_money(document.total, currency),
                styles["grand_total"],
            ),
        ]],
        colWidths=[
            content_width * 0.65,
            content_width * 0.35,
        ],
    )

    grand_total.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), color_accent),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 9),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ])
    )

    elements = [
        Spacer(1, 3 * mm),

        HRFlowable(
            width="100%",
            thickness=0.8,
            color=color_border,
            spaceBefore=0,
            spaceAfter=3 * mm,
        ),

        table,
        Spacer(1, 2 * mm),
        grand_total,
    ]

    if document.notes:
        elements.extend([
            Spacer(1, 5 * mm),
            Paragraph("<b>Observaciones</b>", styles["bold"]),
            Paragraph(_safe(document.notes), styles["normal"]),
        ])

    return elements


# =====================================================================
# MEDICIÓN REAL DE LOS ELEMENTOS
# =====================================================================

def _measure_flowables(elements, content_width, page_height):
    total = 0

    for element in elements:
        _, height = element.wrap(
            content_width,
            page_height,
        )

        total += height
        total += getattr(element, "spaceBefore", 0)
        total += getattr(element, "spaceAfter", 0)

    return total


def _build_page_content(
    page_lines,
    document,
    module,
    currency,
    styles,
    first_page,
    previous_amount,
    final_page,
    content_width,
    configuration,
    available_height,
):
    elements = []

    if first_page:
        elements.extend(
            _build_intro(
                document,
                module,
                styles,
                content_width,
                configuration,
            )
        )
    else:
        elements.append(
            _build_carry(
                "SUMA ANTERIOR",
                previous_amount,
                currency,
                styles,
                content_width,
                configuration,
            )
        )
        elements.append(Spacer(1, 3 * mm))

    if page_lines or first_page:
        elements.append(
            _build_lines_table(
                page_lines,
                currency,
                styles,
                content_width,
                configuration,
            )
        )

    if final_page:
        totals_elements = _build_totals(
            document,
            currency,
            styles,
            content_width,
            configuration,
        )

        used_height = _measure_flowables(
            elements + totals_elements,
            content_width,
            available_height,
        )

        remaining_space = max(
            0,
            available_height - used_height,
        )

        if remaining_space > 0:
            elements.append(
                Spacer(1, remaining_space)
            )

        elements.extend(totals_elements)

    else:
        elements.append(Spacer(1, 4 * mm))

        page_amount = sum(
            (
                _decimal(line.line_total)
                for line in page_lines
            ),
            Decimal("0"),
        )

        elements.append(
            _build_carry(
                "SUMA Y SIGUE",
                page_amount + previous_amount,
                currency,
                styles,
                content_width,
                configuration,
            )
        )

    return elements


def _paginate_lines(
    document,
    module,
    lines,
    currency,
    styles,
    page_width,
    page_height,
    margins,
    configuration,
):
    available_height = (
        page_height
        - margins["top"]
        - margins["bottom"]
        - FRAME_PADDING
        - SAFETY_SPACE
    )

    content_width = (
        page_width
        - margins["left"]
        - margins["right"]
    )

    pages = []
    position = 0
    accumulated = Decimal("0")

    while position < len(lines):
        first_page = len(pages) == 0
        remaining_lines = lines[position:]

        final_elements = _build_page_content(
            remaining_lines,
            document,
            module,
            currency,
            styles,
            first_page,
            accumulated,
            True,
            content_width,
            configuration,
            available_height,
        )

        final_height = _measure_flowables(
            final_elements,
            content_width,
            page_height,
        )

        if final_height <= available_height:
            page_total = sum(
                (
                    _decimal(line.line_total)
                    for line in remaining_lines
                ),
                Decimal("0"),
            )

            pages.append({
                "lines": remaining_lines,
                "previous": accumulated,
                "accumulated": accumulated + page_total,
                "final": True,
                "elements": final_elements,
            })

            accumulated += page_total
            position = len(lines)
            break

        best_count = 0
        best_elements = None
        best_total = Decimal("0")

        for count in range(1, len(remaining_lines) + 1):
            candidate_lines = remaining_lines[:count]

            candidate_elements = _build_page_content(
                candidate_lines,
                document,
                module,
                currency,
                styles,
                first_page,
                accumulated,
                False,
                content_width,
                configuration,
                available_height,
            )

            candidate_height = _measure_flowables(
                candidate_elements,
                content_width,
                page_height,
            )

            if candidate_height <= available_height:
                best_count = count
                best_elements = candidate_elements

                best_total = sum(
                    (
                        _decimal(line.line_total)
                        for line in candidate_lines
                    ),
                    Decimal("0"),
                )
            else:
                break

        if best_count == 0:
            raise ValueError(
                "Una línea del documento es demasiado alta para "
                "caber en una página. Revisa la descripción de "
                "esa línea o reduce el tamaño de letra."
            )

        page_lines = remaining_lines[:best_count]
        previous = accumulated
        accumulated += best_total

        pages.append({
            "lines": page_lines,
            "previous": previous,
            "accumulated": accumulated,
            "final": False,
            "elements": best_elements,
        })

        position += best_count

    # Si todas las líneas se han colocado en páginas intermedias,
    # creamos una última página para los totales.
    if not pages or not pages[-1]["final"]:
        first_page = len(pages) == 0

        final_elements = _build_page_content(
            [],
            document,
            module,
            currency,
            styles,
            first_page,
            accumulated,
            True,
            content_width,
            configuration,
            available_height,
        )

        final_height = _measure_flowables(
            final_elements,
            content_width,
            page_height,
        )

        if final_height > available_height:
            raise ValueError(
                "Los datos y totales del documento no caben "
                "en una página. Reduce el tamaño de letra "
                "o los márgenes."
            )

        pages.append({
            "lines": [],
            "previous": accumulated,
            "accumulated": accumulated,
            "final": True,
            "elements": final_elements,
        })

    return pages


# =====================================================================
# CABECERA Y PIE DE PÁGINA
# =====================================================================

def _draw_page(
    canvas,
    company,
    footer_text,
    configuration,
    page_width,
    page_height,
    margins,
):
    canvas.saveState()

    color_accent = _get_color(
        configuration, "primary", "#263F58"
    )
    color_muted = _get_color(
        configuration, "muted", "#666666"
    )
    color_border = _get_color(
        configuration, "border", "#B8B8B8"
    )

    header_config = configuration["header"]
    logo_config = configuration["logo"]
    footer_config = configuration["footer"]
    typography = configuration["typography"]

    font_family = typography.get("family", "Helvetica")
    if font_family not in FONT_OPTIONS:
        font_family = "Helvetica"

    font_bold = {
        "Helvetica": "Helvetica-Bold",
        "Times-Roman": "Times-Bold",
        "Courier": "Courier-Bold",
    }[font_family]

    # -------------------------------------------------------------
    # CABECERA
    # -------------------------------------------------------------

    if header_config.get("show", True):
        company_name = company.legal_name or company.name

        logo_position = logo_config.get("position", "left")
        show_logo = logo_config.get("show", True)

        logo_width = 34 * mm
        logo_height = 19 * mm

        text_x = margins["left"]

        if show_logo and logo_position == "left":
            text_x += 38 * mm

        if show_logo and logo_position == "right":
            text_x = margins["left"]

        canvas.setFont(font_bold, 10)
        canvas.setFillColor(color_accent)

        canvas.drawString(
            text_x,
            page_height - 13 * mm,
            str(company_name)[:90],
        )

        canvas.setFont(font_family, 7.5)
        canvas.setFillColor(color_muted)

        company_details = [
            company.tax_id,
            company.address,
            " ".join(
                str(value)
                for value in [
                    company.postal_code,
                    company.city,
                    company.province,
                    company.country,
                ]
                if value
            ),
            company.phone,
            company.email,
            company.website,
        ]

        y = page_height - 17 * mm

        for detail in company_details:
            if detail:
                canvas.drawString(
                    text_x,
                    y,
                    str(detail)[:110],
                )
                y -= 3.2 * mm

        if show_logo and company.logo:
            try:
                logo_path = Path(company.logo.path)

                if logo_path.is_file():
                    logo_x = (
                        page_width - margins["right"] - logo_width
                        if logo_position == "right"
                        else margins["left"]
                    )

                    canvas.drawImage(
                        str(logo_path),
                        logo_x,
                        page_height - 25 * mm,
                        width=logo_width,
                        height=logo_height,
                        preserveAspectRatio=True,
                        anchor="sw",
                        mask="auto",
                    )
            except (
                OSError,
                ValueError,
                NotImplementedError,
            ):
                pass

        canvas.setStrokeColor(color_border)
        canvas.setLineWidth(0.6)

        canvas.line(
            margins["left"],
            page_height - 28 * mm,
            page_width - margins["right"],
            page_height - 28 * mm,
        )

    # -------------------------------------------------------------
    # PIE DE PÁGINA
    # -------------------------------------------------------------

    if footer_config.get("show", True):
        footer_y = 9 * mm

        canvas.setFont(font_family, 7)
        canvas.setFillColor(color_muted)

        footer = footer_text or company.legal_name or company.name or ""

        canvas.drawString(
            margins["left"],
            footer_y,
            str(footer)[:100],
        )

        if footer_config.get("show_page_number", True):
            canvas.drawRightString(
                page_width - margins["right"],
                footer_y,
                f"Página {canvas.getPageNumber()}",
            )

        canvas.setStrokeColor(color_border)
        canvas.setLineWidth(0.5)

        canvas.line(
            margins["left"],
            14 * mm,
            page_width - margins["right"],
            14 * mm,
        )

    canvas.restoreState()


# =====================================================================
# GENERADOR PÚBLICO
# =====================================================================

def generate_document_pdf(document, module, template=None):
    """
    Genera el PDF de un documento de ventas o compras.

    Parámetros:
        document: SalesDocument o PurchaseDocument.
        module: 'sales' o 'purchases'.
        template: plantilla DocumentTemplate opcional.

    Devuelve:
        bytes del PDF generado.
    """

    if module not in ("sales", "purchases"):
        raise ValueError(
            "El módulo debe ser 'sales' o 'purchases'."
        )

    if document is None:
        raise ValueError(
            "No se ha indicado ningún documento."
        )

    company = document.company
    currency = company.currency or "EUR"

    template_configuration = (
        template.configuration
        if template is not None
        else None
    )

    configuration = _merge_configuration(
        template_configuration
    )

    page_width, page_height = _get_page_size(configuration)
    margins = _get_margins(configuration)

    content_width = (
        page_width
        - margins["left"]
        - margins["right"]
    )

    if content_width <= 0:
        raise ValueError(
            "Los márgenes configurados no dejan espacio para el documento."
        )

    styles = _get_styles(configuration)

    lines = list(
        document.lines.all().order_by("position", "id")
    )

    pages = _paginate_lines(
        document,
        module,
        lines,
        currency,
        styles,
        page_width,
        page_height,
        margins,
        configuration,
    )

    footer_text = ""

    if template is not None:
        footer_text = template.footer_text or ""

    buffer = BytesIO()

    pdf = SimpleDocTemplate(
        buffer,
        pagesize=(page_width, page_height),
        rightMargin=margins["right"],
        leftMargin=margins["left"],
        topMargin=margins["top"],
        bottomMargin=margins["bottom"],
        title=(
            f"{document.number} - "
            f"{_get_document_title(document, module)}"
        ),
        author=company.legal_name or company.name,
    )

    story = []

    for index, page in enumerate(pages):
        if index > 0:
            story.append(PageBreak())

        story.append(
            KeepTogether(page["elements"])
        )

    def draw_page(canvas, doc):
        _draw_page(
            canvas,
            company,
            footer_text,
            configuration,
            page_width,
            page_height,
            margins,
        )

    pdf.build(
        story,
        onFirstPage=draw_page,
        onLaterPages=draw_page,
    )

    result = buffer.getvalue()
    buffer.close()

    return result

