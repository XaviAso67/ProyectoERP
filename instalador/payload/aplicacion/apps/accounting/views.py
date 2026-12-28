
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_date

from apps.accounts.permissions import has_company_permission

from .forms import JournalEntryForm, JournalLineFormSet
from .models import Account, Journal, JournalEntry, JournalLine
from .services import (
    create_journal_entry,
    update_journal_entry,
    delete_draft_journal_entry,
    post_journal_entry,
    reverse_journal_entry,
)


def _get_company(request):
    return getattr(request, "current_company", None)


def _require_accounting_permission(request, permission_code):
    if not has_company_permission(request, permission_code):
        raise PermissionDenied(
            "No tienes permiso para realizar esta operación en la empresa activa."
        )


def _is_manual_entry(entry):
    return not entry.source_type and entry.source_id is None


def _get_entry_lines_initial(entry):
    return [
        {
            "account": line.account_id,
            "description": line.description,
            "debit": line.debit,
            "credit": line.credit,
        }
        for line in entry.lines.select_related("account").order_by("position", "id")
    ]


def _formset_lines(formset):
    lines = []

    for form in formset.forms:
        data = getattr(form, "cleaned_data", None)

        if not data or data.get("DELETE"):
            continue

        account = data.get("account")
        if account is None:
            continue

        lines.append({
            "account": account,
            "description": data.get("description") or "",
            "debit": data.get("debit") or 0,
            "credit": data.get("credit") or 0,
        })

    return lines


def _show_validation_error(request, error):
    if hasattr(error, "messages"):
        for message in error.messages:
            messages.error(request, message)
    else:
        messages.error(request, str(error))


def _parse_period(request):
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()

    parsed_date_from = parse_date(date_from)
    parsed_date_to = parse_date(date_to)

    if not parsed_date_from:
        date_from = ""

    if not parsed_date_to:
        date_to = ""

    return date_from, date_to, parsed_date_from, parsed_date_to


# ============================================================
# LIBRO DIARIO
# ============================================================

@login_required
def index(request):
    company = _get_company(request)

    if company is None:
        return render(request, "core/no_company.html")

    _require_accounting_permission(request, "accounting.view")

    entries = (
        JournalEntry.objects
        .filter(company=company)
        .select_related("journal_record")
        .order_by("-entry_date", "-id")
    )

    search = request.GET.get("q", "").strip()

    if search:
        entries = entries.filter(
            Q(number__icontains=search)
            | Q(description__icontains=search)
            | Q(external_reference__icontains=search)
            | Q(source_type__icontains=search)
        )

    selected_journal = request.GET.get("journal", "").strip()

    if selected_journal:
        entries = entries.filter(
            journal_record_id=selected_journal,
            journal_record__company=company,
        )

    selected_status = request.GET.get("status", "").strip()

    if selected_status == "posted":
        entries = entries.filter(posted=True)
    elif selected_status == "draft":
        entries = entries.filter(posted=False)
    else:
        selected_status = ""

    date_from, date_to, parsed_from, parsed_to = _parse_period(request)

    if parsed_from:
        entries = entries.filter(entry_date__gte=parsed_from)

    if parsed_to:
        entries = entries.filter(entry_date__lte=parsed_to)

    paginator = Paginator(entries, 25)
    page_obj = paginator.get_page(request.GET.get("page"))

    pagination_params = request.GET.copy()
    pagination_params.pop("page", None)

    context = {
        "company": company,
        "page_obj": page_obj,
        "entries": page_obj.object_list,
        "total_entries": paginator.count,
        "journals": Journal.objects.filter(
            company=company,
            active=True,
        ).order_by("code"),
        "search": search,
        "selected_journal": selected_journal,
        "selected_status": selected_status,
        "date_from": date_from,
        "date_to": date_to,
        "pagination_query": pagination_params.urlencode(),
    }

    return render(request, "accounting/journal_entry_list.html", context)


# ============================================================
# PLAN CONTABLE
# ============================================================

@login_required
def account_plan(request):
    company = _get_company(request)

    if company is None:
        return render(request, "core/no_company.html")

    _require_accounting_permission(request, "accounts.view")

    accounts = (
        Account.objects
        .filter(company=company)
        .select_related("parent")
        .order_by("code")
    )

    search = request.GET.get("q", "").strip()

    if search:
        accounts = accounts.filter(
            Q(code__icontains=search)
            | Q(name__icontains=search)
            | Q(description__icontains=search)
        )

    selected_type = request.GET.get("type", "").strip()
    valid_types = {choice[0] for choice in Account.ACCOUNT_TYPES}

    if selected_type in valid_types:
        accounts = accounts.filter(account_type=selected_type)
    else:
        selected_type = ""

    selected_level = request.GET.get("level", "all").strip()

    if selected_level == "groups":
        accounts = accounts.filter(is_group=True)
    elif selected_level == "movement":
        accounts = accounts.filter(is_group=False)
    else:
        selected_level = "all"

    selected_status = request.GET.get("status", "active").strip()

    if selected_status == "all":
        pass
    elif selected_status == "inactive":
        accounts = accounts.filter(active=False)
    else:
        selected_status = "active"
        accounts = accounts.filter(active=True)

    paginator = Paginator(accounts, 50)
    page_obj = paginator.get_page(request.GET.get("page"))

    pagination_params = request.GET.copy()
    pagination_params.pop("page", None)

    context = {
        "company": company,
        "accounts": page_obj.object_list,
        "page_obj": page_obj,
        "total_accounts": paginator.count,
        "search": search,
        "selected_type": selected_type,
        "selected_level": selected_level,
        "selected_status": selected_status,
        "account_types": Account.ACCOUNT_TYPES,
        "pagination_query": pagination_params.urlencode(),
    }

    return render(request, "accounting/account_plan.html", context)


# ============================================================
# LIBRO MAYOR
# ============================================================

@login_required
def general_ledger(request):
    company = _get_company(request)

    if company is None:
        return render(request, "core/no_company.html")

    _require_accounting_permission(request, "accounting.view")

    accounts = Account.objects.filter(
        company=company,
        is_group=False,
        active=True,
    ).order_by("code")

    account_id = request.GET.get("account", "").strip()
    account = None

    if account_id:
        account = get_object_or_404(
            Account.objects.filter(
                company=company,
                is_group=False,
            ),
            pk=account_id,
        )

    date_from, date_to, parsed_from, parsed_to = _parse_period(request)

    selected_journal = request.GET.get("journal", "").strip()

    movements = JournalLine.objects.filter(
        entry__company=company,
        entry__posted=True,
        account__company=company,
    ).select_related(
        "entry",
        "entry__journal_record",
        "account",
    )

    opening_debit = Decimal("0.00")
    opening_credit = Decimal("0.00")
    opening_balance = Decimal("0.00")
    total_debit = Decimal("0.00")
    total_credit = Decimal("0.00")
    ledger_rows = []

    if account is not None:
        movements = movements.filter(account=account)

        if selected_journal:
            movements = movements.filter(
                entry__journal_record_id=selected_journal,
                entry__journal_record__company=company,
            )

        if parsed_from:
            opening_totals = movements.filter(
                entry__entry_date__lt=parsed_from,
            ).aggregate(
                debit=Sum("debit"),
                credit=Sum("credit"),
            )

            opening_debit = opening_totals["debit"] or Decimal("0.00")
            opening_credit = opening_totals["credit"] or Decimal("0.00")
            opening_balance = opening_debit - opening_credit

            movements = movements.filter(
                entry__entry_date__gte=parsed_from,
            )

        if parsed_to:
            movements = movements.filter(
                entry__entry_date__lte=parsed_to,
            )

        movements = movements.order_by(
            "entry__entry_date",
            "entry__id",
            "position",
            "id",
        )

        running_balance = opening_balance

        for line in movements:
            running_balance += line.debit - line.credit

            ledger_rows.append({
                "line": line,
                "balance": running_balance,
                "balance_side": (
                    "Deudor" if running_balance > 0
                    else "Acreedor" if running_balance < 0
                    else "Saldado"
                ),
            })

            total_debit += line.debit
            total_credit += line.credit

    closing_balance = opening_balance + total_debit - total_credit

    context = {
        "company": company,
        "accounts": accounts,
        "account": account,
        "ledger_rows": ledger_rows,
        "date_from": date_from,
        "date_to": date_to,
        "selected_journal": selected_journal,
        "journals": Journal.objects.filter(
            company=company,
            active=True,
        ).order_by("code"),
        "opening_debit": opening_debit,
        "opening_credit": opening_credit,
        "opening_balance": opening_balance,
        "total_debit": total_debit,
        "total_credit": total_credit,
        "closing_balance": closing_balance,
        "closing_balance_side": (
            "Deudor" if closing_balance > 0
            else "Acreedor" if closing_balance < 0
            else "Saldado"
        ),
    }

    return render(request, "accounting/general_ledger.html", context)


# ============================================================
# BALANCE DE SUMAS Y SALDOS
# ============================================================

@login_required
def trial_balance(request):
    company = _get_company(request)

    if company is None:
        return render(request, "core/no_company.html")

    _require_accounting_permission(request, "accounting.view")

    date_from, date_to, parsed_from, parsed_to = _parse_period(request)

    include_zero = request.GET.get("include_zero") == "1"

    accounts = Account.objects.filter(
        company=company,
        is_group=False,
    ).order_by("code")

    base_lines = JournalLine.objects.filter(
        entry__company=company,
        entry__posted=True,
        account__company=company,
        account__is_group=False,
    )

    opening_by_account = {}

    if parsed_from:
        opening_data = (
            base_lines
            .filter(entry__entry_date__lt=parsed_from)
            .values("account_id")
            .annotate(
                debit=Sum("debit"),
                credit=Sum("credit"),
            )
        )

        opening_by_account = {
            item["account_id"]: {
                "debit": item["debit"] or Decimal("0.00"),
                "credit": item["credit"] or Decimal("0.00"),
            }
            for item in opening_data
        }

    period_lines = base_lines

    if parsed_from:
        period_lines = period_lines.filter(
            entry__entry_date__gte=parsed_from,
        )

    if parsed_to:
        period_lines = period_lines.filter(
            entry__entry_date__lte=parsed_to,
        )

    period_data = (
        period_lines
        .values("account_id")
        .annotate(
            debit=Sum("debit"),
            credit=Sum("credit"),
        )
    )

    period_by_account = {
        item["account_id"]: {
            "debit": item["debit"] or Decimal("0.00"),
            "credit": item["credit"] or Decimal("0.00"),
        }
        for item in period_data
    }

    rows = []

    total_opening_debit = Decimal("0.00")
    total_opening_credit = Decimal("0.00")
    total_period_debit = Decimal("0.00")
    total_period_credit = Decimal("0.00")
    total_closing_debit = Decimal("0.00")
    total_closing_credit = Decimal("0.00")

    for account in accounts:
        opening = opening_by_account.get(account.pk, {})
        period = period_by_account.get(account.pk, {})

        opening_debit_raw = opening.get("debit", Decimal("0.00"))
        opening_credit_raw = opening.get("credit", Decimal("0.00"))
        period_debit = period.get("debit", Decimal("0.00"))
        period_credit = period.get("credit", Decimal("0.00"))

        opening_net = opening_debit_raw - opening_credit_raw

        opening_debit = (
            opening_net if opening_net > 0 else Decimal("0.00")
        )

        opening_credit = (
            abs(opening_net) if opening_net < 0 else Decimal("0.00")
        )

        closing_net = opening_net + period_debit - period_credit

        closing_debit = (
            closing_net if closing_net > 0 else Decimal("0.00")
        )

        closing_credit = (
            abs(closing_net) if closing_net < 0 else Decimal("0.00")
        )

        has_movements = any((
            opening_debit_raw,
            opening_credit_raw,
            period_debit,
            period_credit,
        ))

        if not include_zero and not has_movements:
            continue

        rows.append({
            "account": account,
            "opening_debit": opening_debit,
            "opening_credit": opening_credit,
            "period_debit": period_debit,
            "period_credit": period_credit,
            "closing_debit": closing_debit,
            "closing_credit": closing_credit,
        })

        total_opening_debit += opening_debit
        total_opening_credit += opening_credit
        total_period_debit += period_debit
        total_period_credit += period_credit
        total_closing_debit += closing_debit
        total_closing_credit += closing_credit

    context = {
        "company": company,
        "rows": rows,
        "date_from": date_from,
        "date_to": date_to,
        "include_zero": include_zero,
        "total_accounts": len(rows),
        "total_opening_debit": total_opening_debit,
        "total_opening_credit": total_opening_credit,
        "total_period_debit": total_period_debit,
        "total_period_credit": total_period_credit,
        "total_closing_debit": total_closing_debit,
        "total_closing_credit": total_closing_credit,
        "period_difference": total_period_debit - total_period_credit,
        "closing_difference": total_closing_debit - total_closing_credit,
    }

    return render(
        request,
        "accounting/trial_balance.html",
        context,
    )


# ============================================================
# DETALLE DE ASIENTO
# ============================================================

@login_required
def detail(request, entry_id):
    company = _get_company(request)

    if company is None:
        return render(request, "core/no_company.html")

    _require_accounting_permission(request, "accounting.view")

    entry = get_object_or_404(
        JournalEntry.objects
        .filter(company=company)
        .select_related("journal_record")
        .prefetch_related("lines__account"),
        pk=entry_id,
    )

    reversal_entry = JournalEntry.objects.filter(
        company=company,
        source_type="journal_entry_reversal",
        source_id=entry.pk,
    ).first()

    is_reversal = entry.source_type == "journal_entry_reversal"

    context = {
        "company": company,
        "entry": entry,
        "lines": entry.lines.all().order_by("position", "id"),
        "is_manual_entry": _is_manual_entry(entry),
        "can_edit_entry": has_company_permission(
            request,
            "accounting.edit",
        ),
        "can_post_entry": has_company_permission(
            request,
            "accounting.post",
        ),
        "can_reverse_entry": (
            entry.posted
            and _is_manual_entry(entry)
            and not is_reversal
            and reversal_entry is None
            and has_company_permission(request, "accounting.post")
        ),
        "is_reversal": is_reversal,
        "reversal_entry": reversal_entry,
    }

    return render(request, "accounting/journal_entry_detail.html", context)


# ============================================================
# CREAR ASIENTO
# ============================================================

@login_required
def create(request):
    company = _get_company(request)

    if company is None:
        return render(request, "core/no_company.html")

    _require_accounting_permission(request, "accounting.create")

    if request.method == "POST":
        form = JournalEntryForm(request.POST, company=company)

        formset = JournalLineFormSet(
            request.POST,
            form_kwargs={"company": company},
            prefix="lines",
        )

        if form.is_valid() and formset.is_valid():
            try:
                entry = create_journal_entry(
                    company=company,
                    journal=form.cleaned_data["journal"],
                    entry_date=form.cleaned_data["entry_date"],
                    description=form.cleaned_data["description"],
                    external_reference=form.cleaned_data["external_reference"],
                    lines=_formset_lines(formset),
                )

                messages.success(
                    request,
                    "El asiento se ha guardado como borrador.",
                )

                return redirect("accounting:detail", entry_id=entry.pk)

            except ValidationError as error:
                _show_validation_error(request, error)

    else:
        form = JournalEntryForm(company=company)

        formset = JournalLineFormSet(
            form_kwargs={"company": company},
            prefix="lines",
        )

    return render(
        request,
        "accounting/journal_entry_form.html",
        {
            "company": company,
            "form": form,
            "formset": formset,
            "is_edit": False,
        },
    )


# ============================================================
# EDITAR BORRADOR
# ============================================================

@login_required
def edit(request, entry_id):
    company = _get_company(request)

    if company is None:
        return render(request, "core/no_company.html")

    _require_accounting_permission(request, "accounting.edit")

    entry = get_object_or_404(
        JournalEntry.objects.filter(
            company=company,
        ).select_related("journal_record"),
        pk=entry_id,
    )

    if entry.posted or not _is_manual_entry(entry):
        messages.error(
            request,
            "Este asiento no se puede modificar manualmente.",
        )
        return redirect("accounting:detail", entry_id=entry.pk)

    initial_lines = _get_entry_lines_initial(entry)

    if request.method == "POST":
        form = JournalEntryForm(request.POST, company=company)

        formset = JournalLineFormSet(
            request.POST,
            form_kwargs={"company": company},
            prefix="lines",
        )

        if form.is_valid() and formset.is_valid():
            try:
                update_journal_entry(
                    entry=entry,
                    entry_date=form.cleaned_data["entry_date"],
                    description=form.cleaned_data["description"],
                    external_reference=form.cleaned_data["external_reference"],
                    lines=_formset_lines(formset),
                )

                messages.success(
                    request,
                    "El borrador se ha actualizado correctamente.",
                )

                return redirect("accounting:detail", entry_id=entry.pk)

            except ValidationError as error:
                _show_validation_error(request, error)

    else:
        form = JournalEntryForm(
            company=company,
            initial={
                "journal": entry.journal_record_id,
                "entry_date": entry.entry_date,
                "description": entry.description,
                "external_reference": entry.external_reference,
            },
        )

        formset = JournalLineFormSet(
            initial=initial_lines,
            form_kwargs={"company": company},
            prefix="lines",
        )

    return render(
        request,
        "accounting/journal_entry_form.html",
        {
            "company": company,
            "entry": entry,
            "form": form,
            "formset": formset,
            "is_edit": True,
        },
    )


# ============================================================
# ELIMINAR BORRADOR
# ============================================================

@login_required
def delete(request, entry_id):
    company = _get_company(request)

    if company is None:
        return render(request, "core/no_company.html")

    if request.method != "POST":
        return redirect("accounting:detail", entry_id=entry_id)

    _require_accounting_permission(request, "accounting.edit")

    entry = get_object_or_404(
        JournalEntry.objects.filter(company=company),
        pk=entry_id,
    )

    if entry.posted or not _is_manual_entry(entry):
        messages.error(
            request,
            "Este asiento no se puede eliminar manualmente.",
        )
        return redirect("accounting:detail", entry_id=entry.pk)

    try:
        delete_draft_journal_entry(entry)

        messages.success(
            request,
            "El borrador se ha eliminado correctamente.",
        )

        return redirect("accounting:index")

    except ValidationError as error:
        _show_validation_error(request, error)

    return redirect("accounting:detail", entry_id=entry.pk)


# ============================================================
# CONTABILIZAR ASIENTO MANUAL
# ============================================================

@login_required
def post(request, entry_id):
    company = _get_company(request)

    if company is None:
        return render(request, "core/no_company.html")

    if request.method != "POST":
        return redirect("accounting:detail", entry_id=entry_id)

    _require_accounting_permission(request, "accounting.post")

    entry = get_object_or_404(
        JournalEntry.objects.filter(company=company),
        pk=entry_id,
    )

    if not _is_manual_entry(entry):
        messages.error(
            request,
            "Este asiento no se puede contabilizar desde la gestión manual.",
        )
        return redirect("accounting:detail", entry_id=entry.pk)

    try:
        post_journal_entry(entry)
        entry.refresh_from_db()

        messages.success(
            request,
            f"El asiento se ha contabilizado correctamente: {entry.number}.",
        )

    except ValidationError as error:
        _show_validation_error(request, error)

    return redirect("accounting:detail", entry_id=entry.pk)


# ============================================================
# REVERTIR ASIENTO CONTABILIZADO
# ============================================================

@login_required
def reverse(request, entry_id):
    company = _get_company(request)

    if company is None:
        return render(request, "core/no_company.html")

    if request.method != "POST":
        return redirect("accounting:detail", entry_id=entry_id)

    _require_accounting_permission(request, "accounting.post")

    entry = get_object_or_404(
        JournalEntry.objects.select_related("journal_record"),
        pk=entry_id,
        company=company,
    )

    if not entry.posted:
        messages.error(
            request,
            "Solo se pueden revertir asientos contabilizados.",
        )
        return redirect("accounting:detail", entry_id=entry.pk)

    if not _is_manual_entry(entry):
        messages.error(
            request,
            "Solo se pueden revertir asientos manuales desde esta pantalla. "
            "Los asientos vinculados a documentos deben revertirse desde "
            "su módulo correspondiente.",
        )
        return redirect("accounting:detail", entry_id=entry.pk)

    if entry.source_type == "journal_entry_reversal":
        messages.error(
            request,
            "No se puede revertir un asiento de reversión.",
        )
        return redirect("accounting:detail", entry_id=entry.pk)

    if JournalEntry.objects.filter(
        company=company,
        source_type="journal_entry_reversal",
        source_id=entry.pk,
    ).exists():
        messages.error(
            request,
            "Este asiento ya tiene una reversión.",
        )
        return redirect("accounting:detail", entry_id=entry.pk)

    reversal_date = parse_date(
        request.POST.get("reversal_date", "")
    )

    if not reversal_date:
        messages.error(
            request,
            "Debes indicar una fecha válida para la reversión.",
        )
        return redirect("accounting:detail", entry_id=entry.pk)

    description = request.POST.get("description", "").strip()

    try:
        reversal = reverse_journal_entry(
            entry=entry,
            reversal_date=reversal_date,
            description=description or None,
        )

        messages.success(
            request,
            f"El asiento {entry.number} se ha revertido correctamente. "
            f"Nuevo asiento: {reversal.number}.",
        )

        return redirect(
            "accounting:detail",
            entry_id=reversal.pk,
        )

    except ValidationError as error:
        _show_validation_error(request, error)

    except Exception:
        messages.error(
            request,
            "No se ha podido realizar la reversión del asiento.",
        )

    return redirect("accounting:detail", entry_id=entry.pk)
