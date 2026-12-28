
import re
import ssl
import urllib.request
from html.parser import HTMLParser

import certifi

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounting.models import (
    ChartOfAccounts,
    ChartOfAccountsAccount,
)


SOURCE_URL = (
    "https://www.boe.es/buscar/act.php"
    "?id=BOE-A-2007-19884"
    "&p=20241221"
    "&tn=1"
)

CHART_CODE = "ES_PGC_GENERAL"
CHART_NAME = "Plan General de Contabilidad español"
CHART_VERSION = "RD1514/2007-BOE-2024-12-21"

GROUPS = {
    "1": "Financiación básica",
    "2": "Activo no corriente",
    "3": "Existencias",
    "4": "Acreedores y deudores por operaciones comerciales",
    "5": "Cuentas financieras",
    "6": "Compras y gastos",
    "7": "Ventas e ingresos",
    "8": "Gastos imputados al patrimonio neto",
    "9": "Ingresos imputados al patrimonio neto",
}


class PGCPageParser(HTMLParser):
    """Analiza los contenedores grupo1 ... grupo9 del BOE."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.current_group = None
        self.div_group_stack = []
        self.current_row = None
        self.current_cell = None
        self.rows = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)

        if tag == "div":
            self.div_group_stack.append(self.current_group)
            element_id = attrs.get("id", "")
            match = re.fullmatch(r"grupo([1-9])", element_id)

            if match:
                self.current_group = match.group(1)

        elif tag == "tr" and self.current_group is not None:
            self.current_row = []

        elif tag in ("td", "th") and self.current_row is not None:
            self.current_cell = []

    def handle_data(self, data):
        if self.current_cell is not None:
            self.current_cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.current_cell is not None:
            value = " ".join(self.current_cell)
            value = re.sub(r"\s+", " ", value).strip()
            self.current_row.append(value)
            self.current_cell = None

        elif tag == "tr" and self.current_row is not None:
            self.rows.append({
                "group": self.current_group,
                "cells": self.current_row,
            })
            self.current_row = None
            self.current_cell = None

        elif tag == "div":
            if self.div_group_stack:
                self.current_group = self.div_group_stack.pop()


def download_source(url):
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "MiProyectoERP/1.0 (PGC catalog importer)",
            "Accept": "text/html",
        },
    )

    try:
        context = ssl.create_default_context(cafile=certifi.where())

        with urllib.request.urlopen(
            request,
            context=context,
            timeout=60,
        ) as response:
            content = response.read()
            charset = (
                response.headers.get_content_charset()
                or "utf-8"
            )

            return content.decode(charset, errors="replace")

    except Exception as exc:
        raise CommandError(
            f"No se ha podido descargar el documento del BOE: {exc}"
        ) from exc


def extract_accounts(html):
    parser = PGCPageParser()
    parser.feed(html)
    parser.close()

    extracted = {}
    group_rows = {group: 0 for group in GROUPS}

    code_pattern = re.compile(r"^\s*(\d{2,4})\.\s*(.*?)\s*$")

    for row in parser.rows:
        group = row["group"]
        cells = row["cells"]

        if group not in GROUPS:
            continue

        code_index = None
        code = None
        inline_name = ""

        for index, cell in enumerate(cells):
            match = code_pattern.fullmatch(cell)

            if match:
                code_index = index
                code = match.group(1)
                inline_name = match.group(2).strip()
                break

        if code is None:
            continue

        name = inline_name

        if not name:
            for cell in cells[code_index + 1:]:
                if cell.strip():
                    name = cell.strip()
                    break

        name = re.sub(r"\s+", " ", name).strip()

        if not name or not code.startswith(group):
            continue

        previous_name = extracted.get(code)

        if previous_name and previous_name != name:
            raise CommandError(
                f"El código {code} aparece con dos denominaciones: "
                f"{previous_name!r} y {name!r}"
            )

        extracted[code] = name
        group_rows[group] += 1

    return extracted, group_rows


def classify_account(code):
    """Clasificación contable orientativa del PGC español."""

    if not code or not code.isdigit():
        return "other"

    if code.startswith(("10", "11", "12", "13")):
        return "equity"

    if code.startswith(("14", "15", "16", "17", "18", "19")):
        return "liability"

    if code.startswith(("2", "3")):
        return "asset"

    # Grupo 4.
    if code.startswith("407"):
        return "asset"

    if code.startswith((
        "400", "401", "403", "404", "405",
        "410", "411", "419",
    )):
        return "liability"

    if code.startswith((
        "430", "431", "432", "433", "434",
        "435", "436", "437", "440", "441",
        "446", "449", "460",
    )):
        return "asset"

    if code.startswith(("438", "465", "466")):
        return "liability"

    if code.startswith(("470", "471", "472", "473", "474")):
        return "asset"

    if code.startswith(("475", "476", "477", "479", "485")):
        return "liability"

    if code.startswith(("480", "486")):
        return "asset"

    if code.startswith(("490", "493")):
        return "asset"

    if code.startswith("499"):
        return "liability"

    # Grupo 5.
    if code.startswith(("50", "51", "52")):
        return "liability"

    if code.startswith(("53", "54")):
        return "asset"

    # Derivados financieros a corto plazo.
    if code.startswith(("5590", "5593")):
        return "asset"

    if code.startswith(("5595", "5598")):
        return "liability"

    # Grupo 55.
    if code.startswith("55"):
        if code.startswith(("556", "558")):
            return "asset"

        if code.startswith("557"):
            return "equity"

        return "other"

    # Grupo 56.
    if code.startswith(("560", "561", "568", "569")):
        return "liability"

    if code.startswith(("565", "566", "567")):
        return "asset"

    # Grupo 57.
    if code.startswith("57"):
        return "asset"

    # Grupo 58.
    if code.startswith(("580", "581", "582", "583", "584")):
        return "asset"

    if code.startswith(("585", "586", "587", "588", "589")):
        return "liability"

    # Grupo 59.
    if code.startswith(("593", "594", "595", "597", "598", "599")):
        return "asset"

    if code.startswith("6"):
        return "expense"

    if code.startswith("7"):
        return "income"

    if code.startswith(("8", "9")):
        return "other"

    return "other"


def classify_normal_balance(code):
    """
    Saldo normal orientativo de las cuentas finales del PGC.

    debit: saldo normal deudor.
    credit: saldo normal acreedor.
    variable: saldo que puede ser deudor o acreedor, o no asignado.
    """

    if not code or not code.isdigit():
        return "variable"

    # Grupo 1: cuentas con saldo deudor dentro del patrimonio neto.
    if code.startswith(("103", "104", "108", "109", "121", "557")):
        return "debit"

    if code.startswith("129"):
        return "variable"

    if code.startswith("1"):
        return "credit"

    # Grupo 2: amortizaciones acumuladas y deterioros.
    if code.startswith(("28", "29")):
        return "credit"

    if code.startswith("2"):
        return "debit"

    # Grupo 3: deterioros de existencias.
    if code.startswith("39"):
        return "credit"

    if code.startswith("3"):
        return "debit"

    # Grupo 4: proveedores, acreedores y anticipos de clientes.
    if code.startswith((
        "400", "401", "403", "404", "405",
        "410", "411", "419", "438",
        "465", "466", "475", "476", "477",
        "479", "485", "499",
    )):
        return "credit"

    if code.startswith(("490", "493")):
        return "credit"

    if code.startswith((
        "407", "430", "431", "432", "433", "434",
        "435", "436", "437", "440", "441", "446",
        "449", "460", "470", "471", "472", "473",
        "474", "480", "486",
    )):
        return "debit"

    # Grupo 5.
    if code.startswith(("50", "51", "52")):
        return "credit"

    if code.startswith(("53", "54")):
        return "debit"

    # Derivados financieros: antes de la regla general del grupo 55.
    if code.startswith(("5590", "5593")):
        return "debit"

    if code.startswith(("5595", "5598")):
        return "credit"

    # Grupo 55: cuentas corrientes y especiales.
    if code.startswith("55"):
        if code.startswith(("556", "557", "558")):
            return "debit"

        return "variable"

    # Grupo 56.
    if code.startswith(("560", "561", "568", "569")):
        return "credit"

    if code.startswith(("565", "566", "567")):
        return "debit"

    # Grupo 57.
    if code.startswith("57"):
        return "debit"

    # Grupo 58.
    if code.startswith(("580", "581", "582", "583", "584")):
        return "debit"

    if code.startswith(("585", "586", "587", "588", "589")):
        return "credit"

    # Grupo 59: deterioros de activos financieros.
    if code.startswith(("593", "594", "595", "597", "598", "599")):
        return "credit"

    # Grupos 6, 7, 8 y 9.
    if code.startswith("6"):
        return "debit"

    if code.startswith("7"):
        return "credit"

    if code.startswith("8"):
        return "debit"

    if code.startswith("9"):
        return "credit"

    return "variable"


def get_parent_code(code, available_codes):
    candidates = [
        candidate
        for candidate in available_codes
        if candidate != code
        and len(candidate) < len(code)
        and code.startswith(candidate)
    ]

    if not candidates:
        return None

    return max(candidates, key=len)


def validate_extraction(extracted, group_rows):
    if not extracted:
        raise CommandError(
            "No se ha podido extraer ninguna cuenta del BOE."
        )

    missing_groups = [
        group
        for group in GROUPS
        if group_rows.get(group, 0) == 0
    ]

    if missing_groups:
        raise CommandError(
            "No se han encontrado cuentas en estos grupos: "
            + ", ".join(missing_groups)
        )

    if len(extracted) < 150:
        raise CommandError(
            f"Solo se han extraído {len(extracted)} cuentas. "
            "No se realizará ninguna importación."
        )

    for code, name in extracted.items():
        if not code.isdigit() or not name:
            raise CommandError(
                f"Registro no válido: código={code!r}, nombre={name!r}"
            )


class Command(BaseCommand):

    help = (
        "Importa el cuadro de cuentas del PGC general español "
        "desde el BOE."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Guarda los datos en la base de datos.",
        )

        parser.add_argument(
            "--url",
            default=SOURCE_URL,
            help="URL de la fuente oficial del BOE.",
        )

    def handle(self, *args, **options):
        apply_changes = options["apply"]
        url = options["url"]

        self.stdout.write("")
        self.stdout.write(
            self.style.NOTICE(
                "IMPORTACIÓN DEL PLAN GENERAL CONTABLE ESPAÑOL"
            )
        )

        self.stdout.write(f"Fuente: {url}")
        self.stdout.write("Descargando documento oficial...")

        html = download_source(url)

        self.stdout.write(
            f"Documento descargado: {len(html):,} caracteres"
        )

        self.stdout.write("Analizando los nueve grupos del PGC...")

        extracted, group_rows = extract_accounts(html)
        validate_extraction(extracted, group_rows)

        # Incorporamos los nueve grupos principales.
        for code, name in GROUPS.items():
            extracted[code] = name

        codes = sorted(
            extracted,
            key=lambda value: (len(value), int(value)),
        )

        available_codes = set(codes)
        parent_map = {}

        for code in codes:
            if len(code) == 1:
                parent_map[code] = None
            else:
                parent_map[code] = get_parent_code(
                    code,
                    available_codes,
                )

                if parent_map[code] is None:
                    raise CommandError(
                        f"La cuenta {code} no tiene cuenta padre."
                    )

        group_codes = {
            parent
            for parent in parent_map.values()
            if parent is not None
        }

        self.stdout.write("")
        self.stdout.write(
            self.style.SUCCESS(
                f"Registros extraídos: {len(extracted)}"
            )
        )

        for group_code, group_name in GROUPS.items():
            self.stdout.write(
                f"Grupo {group_code}: {group_name} "
                f"({group_rows[group_code]} cuentas extraídas)"
            )

        self.stdout.write("")
        self.stdout.write(
            f"Registros agrupadores: {len(group_codes)}"
        )
        self.stdout.write(
            f"Registros finales: {len(codes) - len(group_codes)}"
        )

        classification_counts = {}
        balance_counts = {}

        for code in codes:
            account_type = (
                "other"
                if len(code) == 1
                else classify_account(code)
            )

            normal_balance = (
                "variable"
                if code in group_codes or len(code) == 1
                else classify_normal_balance(code)
            )

            classification_counts[account_type] = (
                classification_counts.get(account_type, 0) + 1
            )

            balance_counts[normal_balance] = (
                balance_counts.get(normal_balance, 0) + 1
            )

        self.stdout.write("")
        self.stdout.write("Distribución por naturaleza contable:")

        for account_type, count in sorted(classification_counts.items()):
            self.stdout.write(f"  {account_type}: {count}")

        self.stdout.write("")
        self.stdout.write("Distribución por saldo normal:")

        for balance, count in sorted(balance_counts.items()):
            self.stdout.write(f"  {balance}: {count}")

        self.stdout.write("")
        self.stdout.write("Muestra de cuentas extraídas:")

        for code in codes[:20]:
            self.stdout.write(f"  {code:<5} {extracted[code]}")

        self.stdout.write("")
        self.stdout.write("Comprobación de cuentas correctoras:")

        correction_prefixes = (
            "103", "104", "108", "109",
            "28", "29", "39", "49", "59",
            "556", "558",
        )

        correction_count = 0

        for code in codes:
            if not code.startswith(correction_prefixes):
                continue

            if code in group_codes:
                continue

            self.stdout.write(
                f"  {code:<5} "
                f"{classify_account(code):<10} "
                f"{classify_normal_balance(code):<10} "
                f"{extracted[code]}"
            )

            correction_count += 1

        self.stdout.write(
            f"Total de cuentas especiales revisadas: {correction_count}"
        )

        if not apply_changes:
            self.stdout.write("")
            self.stdout.write(
                self.style.WARNING(
                    "SIMULACIÓN: no se ha modificado la base de datos."
                )
            )
            self.stdout.write(
                "Revisa los resultados antes de ejecutar --apply."
            )
            return

        self.stdout.write("")
        self.stdout.write("Guardando catálogo maestro...")

        with transaction.atomic():
            chart, created = ChartOfAccounts.objects.update_or_create(
                code=CHART_CODE,
                defaults={
                    "name": CHART_NAME,
                    "country": "ES",
                    "version": CHART_VERSION,
                    "description": (
                        "Cuadro de cuentas del Plan General de "
                        "Contabilidad español, Real Decreto 1514/2007, "
                        "texto consolidado del BOE."
                    ),
                    "active": True,
                },
            )

            # El PGC general español será el predeterminado.
            ChartOfAccounts.objects.filter(
                is_default=True
            ).exclude(
                pk=chart.pk
            ).update(
                is_default=False
            )

            chart.is_default = True
            chart.active = True
            chart.save(
                update_fields=[
                    "is_default",
                    "active",
                    "updated_at",
                ]
            )

            created_count = 0
            updated_count = 0
            account_objects = {}

            for code in codes:
                parent_code = parent_map[code]

                parent = (
                    account_objects.get(parent_code)
                    if parent_code
                    else None
                )

                is_group = code in group_codes

                defaults = {
                    "name": extracted[code],
                    "description": "",
                    "account_type": (
                        "other"
                        if len(code) == 1
                        else classify_account(code)
                    ),
                    "normal_balance": (
                        "variable"
                        if is_group or len(code) == 1
                        else classify_normal_balance(code)
                    ),
                    "is_group": is_group,
                    "active": True,
                    "sort_order": int(code),
                    "parent": parent,
                }

                account, was_created = (
                    ChartOfAccountsAccount.objects.update_or_create(
                        chart=chart,
                        code=code,
                        defaults=defaults,
                    )
                )

                account_objects[code] = account

                if was_created:
                    created_count += 1
                else:
                    updated_count += 1

            total = ChartOfAccountsAccount.objects.filter(
                chart=chart
            ).count()

            self.stdout.write("")
            self.stdout.write(
                self.style.SUCCESS("IMPORTACIÓN COMPLETADA")
            )

            self.stdout.write(f"Plan: {chart.name}")
            self.stdout.write(f"Código: {chart.code}")
            self.stdout.write(f"Versión: {chart.version}")
            self.stdout.write(f"Creadas: {created_count}")
            self.stdout.write(f"Actualizadas: {updated_count}")
            self.stdout.write(f"Total en catálogo: {total}")
            self.stdout.write("Plan predeterminado: Sí")
