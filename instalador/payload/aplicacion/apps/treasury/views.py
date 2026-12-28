
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import (
    DecimalField,
    ExpressionWrapper,
    F,
    Q,
    Sum,
    Value,
)
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.models import Company
from apps.accounts.permissions import has_company_permission
from apps.core.tenancy import require_company
from apps.sales.models import SalesDueDate

from .forms import (
    BankAccountForm,
    CashRegisterForm,
    SalesPaymentForm,
    SalesPaymentAllocationForm,
    PurchasePaymentForm,
    PurchasePaymentAllocationForm,
)
from .models import (
    BankAccount,
    CashRegister,
    SalesPayment,
    PurchasePayment,
    PurchasePaymentAllocation,
)
from .services import (
    create_sales_payment,
    get_customer_unpaid_due_dates,
    add_payment_allocation,
    remove_payment_allocation,
    post_sales_payment,
    apply_sales_payment_advance,
    create_purchase_payment,
    get_supplier_unpaid_due_dates,
    add_purchase_payment_allocation,
    remove_purchase_payment_allocation,
    post_purchase_payment,
    apply_purchase_payment_advance,
)


def _active_company(request):
    company = require_company(request)
    membership = getattr(request, "company_membership", None)

    if (
        membership is None
        or membership.user_id != request.user.pk
        or membership.company_id != company.pk
        or not membership.active
        or not company.active
        or not request.user.is_active
        or not request.user.active
    ):
        raise PermissionDenied(
            "No tienes acceso a la empresa activa."
        )

    return company


def _require_permission(request, permission_code):
    if not has_company_permission(request, permission_code):
        raise PermissionDenied(
            "No tienes permisos para realizar esta operación."
        )


def _get_customer_due_date_objects(company, customer):
    """
    Obtiene los objetos de vencimiento pendientes de un cliente.

    El servicio devuelve diccionarios con due_date y
    available_amount. Aquí extraemos los objetos para
    utilizarlos en los formularios.
    """
    available_due_dates = get_customer_unpaid_due_dates(
        company=company,
        customer=customer,
    )

    return [
        item["due_date"]
        for item in available_due_dates
        if item.get("due_date") is not None
    ]


def _get_bank_account(account_id, company):
    return get_object_or_404(
        BankAccount.objects.select_related(
            "accounting_account",
            "journal",
        ),
        pk=account_id,
        company=company,
    )


def _get_cash_register(register_id, company):
    return get_object_or_404(
        CashRegister.objects.select_related(
            "accounting_account",
            "journal",
        ),
        pk=register_id,
        company=company,
    )


def _save_treasury_object(instance, company, model):
    """
    Guarda una cuenta bancaria o caja.

    Garantiza que solo exista una cuenta predeterminada
    para cada finalidad dentro de la empresa.
    """
    with transaction.atomic():
        Company.objects.select_for_update().get(pk=company.pk)

        if instance.is_default_for_receipts:
            model.objects.filter(
                company=company,
                active=True,
                is_default_for_receipts=True,
            ).exclude(
                pk=instance.pk,
            ).update(
                is_default_for_receipts=False,
            )

        if instance.is_default_for_payments:
            model.objects.filter(
                company=company,
                active=True,
                is_default_for_payments=True,
            ).exclude(
                pk=instance.pk,
            ).update(
                is_default_for_payments=False,
            )

        instance.company = company
        instance.save()

    return instance


def _toggle_treasury_object(instance, company):
    """
    Activa o desactiva una cuenta sin eliminar su historial.
    """
    with transaction.atomic():
        Company.objects.select_for_update().get(pk=company.pk)

        instance.active = not instance.active

        if (
            not instance.active
            and (
                instance.is_default_for_receipts
                or instance.is_default_for_payments
            )
        ):
            raise ValueError(
                "Antes de desactivar esta cuenta debes quitar "
                "su condición de predeterminada para cobros "
                "y pagos."
            )

        instance.save(update_fields=[
            "active",
            "updated_at",
        ])

    return instance


def _list_treasury_objects(
    request,
    company,
    model,
    search_fields,
    template_name,
    context_name,
    title,
):
    objects = model.objects.filter(company=company)

    search = request.GET.get("q", "").strip()
    status = request.GET.get("status", "active").strip()

    if search:
        search_query = Q()

        for field in search_fields:
            search_query |= Q(**{
                f"{field}__icontains": search,
            })

        objects = objects.filter(search_query)

    if status == "active":
        objects = objects.filter(active=True)
    elif status == "inactive":
        objects = objects.filter(active=False)
    else:
        status = "all"

    total_objects = objects.count()

    paginator = Paginator(objects, 25)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        template_name,
        {
            context_name: page_obj,
            "page_obj": page_obj,
            "search": search,
            "selected_status": status,
            "total_objects": total_objects,
            "title": title,
            "can_create": has_company_permission(
                request,
                "treasury.create",
            ),
            "can_edit": has_company_permission(
                request,
                "treasury.edit",
            ),
        },
    )


# ============================================================
# CUENTAS BANCARIAS
# ============================================================

@login_required
def bank_account_list(request):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.view")

    return _list_treasury_objects(
        request=request,
        company=company,
        model=BankAccount,
        search_fields=[
            "name",
            "bank_name",
            "account_holder",
            "iban",
        ],
        template_name="treasury/bank_account_list.html",
        context_name="accounts",
        title="Cuentas bancarias",
    )


@login_required
def bank_account_detail(request, account_id):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.view")

    account = _get_bank_account(account_id, company)

    return render(
        request,
        "treasury/bank_account_detail.html",
        {
            "account": account,
            "can_edit": has_company_permission(
                request,
                "treasury.edit",
            ),
        },
    )


@login_required
def bank_account_create(request):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.create")

    form = BankAccountForm(
        request.POST or None,
        company=company,
    )
    form.instance.company = company

    if request.method == "POST" and form.is_valid():
        account = form.save(commit=False)

        _save_treasury_object(
            account,
            company,
            BankAccount,
        )

        messages.success(
            request,
            f"La cuenta bancaria {account.name} "
            "se ha creado correctamente.",
        )

        return redirect(
            "treasury:bank_account_detail",
            account_id=account.pk,
        )

    return render(
        request,
        "treasury/bank_account_form.html",
        {
            "form": form,
            "title": "Nueva cuenta bancaria",
            "submit_label": "Crear cuenta bancaria",
        },
    )


@login_required
def bank_account_edit(request, account_id):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.edit")

    account = _get_bank_account(account_id, company)

    form = BankAccountForm(
        request.POST or None,
        instance=account,
        company=company,
    )
    form.instance.company = company

    if request.method == "POST" and form.is_valid():
        account = form.save(commit=False)

        _save_treasury_object(
            account,
            company,
            BankAccount,
        )

        messages.success(
            request,
            f"La cuenta bancaria {account.name} "
            "se ha actualizado correctamente.",
        )

        return redirect(
            "treasury:bank_account_detail",
            account_id=account.pk,
        )

    return render(
        request,
        "treasury/bank_account_form.html",
        {
            "form": form,
            "account": account,
            "title": "Editar cuenta bancaria",
            "submit_label": "Guardar cambios",
        },
    )


@login_required
@require_POST
def bank_account_toggle_active(request, account_id):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.edit")

    account = _get_bank_account(account_id, company)

    try:
        _toggle_treasury_object(account, company)
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        if account.active:
            messages.success(
                request,
                f"La cuenta bancaria {account.name} "
                "se ha reactivado.",
            )
        else:
            messages.warning(
                request,
                f"La cuenta bancaria {account.name} "
                "se ha desactivado. Sus datos se conservan.",
            )

    return redirect(
        "treasury:bank_account_detail",
        account_id=account.pk,
    )


# ============================================================
# CAJAS
# ============================================================

@login_required
def cash_register_list(request):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.view")

    return _list_treasury_objects(
        request=request,
        company=company,
        model=CashRegister,
        search_fields=[
            "name",
            "location",
        ],
        template_name="treasury/cash_register_list.html",
        context_name="registers",
        title="Cajas",
    )


@login_required
def cash_register_detail(request, register_id):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.view")

    register = _get_cash_register(register_id, company)

    return render(
        request,
        "treasury/cash_register_detail.html",
        {
            "register": register,
            "can_edit": has_company_permission(
                request,
                "treasury.edit",
            ),
        },
    )


@login_required
def cash_register_create(request):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.create")

    form = CashRegisterForm(
        request.POST or None,
        company=company,
    )
    form.instance.company = company

    if request.method == "POST" and form.is_valid():
        register = form.save(commit=False)

        _save_treasury_object(
            register,
            company,
            CashRegister,
        )

        messages.success(
            request,
            f"La caja {register.name} "
            "se ha creado correctamente.",
        )

        return redirect(
            "treasury:cash_register_detail",
            register_id=register.pk,
        )

    return render(
        request,
        "treasury/cash_register_form.html",
        {
            "form": form,
            "title": "Nueva caja",
            "submit_label": "Crear caja",
        },
    )


@login_required
def cash_register_edit(request, register_id):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.edit")

    register = _get_cash_register(register_id, company)

    form = CashRegisterForm(
        request.POST or None,
        instance=register,
        company=company,
    )
    form.instance.company = company

    if request.method == "POST" and form.is_valid():
        register = form.save(commit=False)

        _save_treasury_object(
            register,
            company,
            CashRegister,
        )

        messages.success(
            request,
            f"La caja {register.name} "
            "se ha actualizado correctamente.",
        )

        return redirect(
            "treasury:cash_register_detail",
            register_id=register.pk,
        )

    return render(
        request,
        "treasury/cash_register_form.html",
        {
            "form": form,
            "register": register,
            "title": "Editar caja",
            "submit_label": "Guardar cambios",
        },
    )


@login_required
@require_POST
def cash_register_toggle_active(request, register_id):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.edit")

    register = _get_cash_register(register_id, company)

    try:
        _toggle_treasury_object(register, company)
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        if register.active:
            messages.success(
                request,
                f"La caja {register.name} se ha reactivado.",
            )
        else:
            messages.warning(
                request,
                f"La caja {register.name} se ha desactivado. "
                "Sus datos se conservan.",
            )

    return redirect(
        "treasury:cash_register_detail",
        register_id=register.pk,
    )


# ============================================================
# COBROS DE CLIENTES
# ============================================================

@login_required
def sales_payment_list(request):
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.view")

    payments = SalesPayment.objects.filter(
        company=company,
    ).select_related(
        "customer",
        "bank_account",
        "cash_register",
    )

    search = request.GET.get("q", "").strip()
    status = request.GET.get("status", "all").strip()
    payment_method = request.GET.get("method", "all").strip()

    valid_statuses = {
        value for value, label in SalesPayment.STATUS_CHOICES
    }
    valid_methods = {
        value for value, label in SalesPayment.PAYMENT_METHOD_CHOICES
    }

    if search:
        payments = payments.filter(
            Q(number__icontains=search)
            | Q(reference__icontains=search)
            | Q(customer__code__icontains=search)
            | Q(customer__name__icontains=search)
            | Q(customer__legal_name__icontains=search)
            | Q(customer__trade_name__icontains=search)
        )

    if status in valid_statuses:
        payments = payments.filter(status=status)
    else:
        status = "all"

    if payment_method in valid_methods:
        payments = payments.filter(payment_method=payment_method)
    else:
        payment_method = "all"

    total_objects = payments.count()

    total_amount = payments.aggregate(
        total=Coalesce(
            Sum("amount"),
            Value(Decimal("0.00")),
            output_field=DecimalField(
                max_digits=16,
                decimal_places=2,
            ),
        )
    )["total"]

    total_allocated = payments.aggregate(
        total=Coalesce(
            Sum("allocations__amount"),
            Value(Decimal("0.00")),
            output_field=DecimalField(
                max_digits=16,
                decimal_places=2,
            ),
        )
    )["total"]

    posted_payments = payments.filter(
        status=SalesPayment.STATUS_POSTED,
    ).annotate(
        allocated_total=Coalesce(
            Sum("allocations__amount"),
            Value(Decimal("0.00")),
            output_field=DecimalField(
                max_digits=16,
                decimal_places=2,
            ),
        ),
    ).annotate(
        unallocated_total=ExpressionWrapper(
            F("amount") - F("allocated_total"),
            output_field=DecimalField(
                max_digits=16,
                decimal_places=2,
            ),
        ),
    )

    total_advances = posted_payments.aggregate(
        total=Coalesce(
            Sum("unallocated_total"),
            Value(Decimal("0.00")),
            output_field=DecimalField(
                max_digits=16,
                decimal_places=2,
            ),
        )
    )["total"]

    payments = payments.annotate(
        allocated_total=Coalesce(
            Sum("allocations__amount"),
            Value(Decimal("0.00")),
            output_field=DecimalField(
                max_digits=16,
                decimal_places=2,
            ),
        ),
    ).annotate(
        unallocated_total=ExpressionWrapper(
            F("amount") - F("allocated_total"),
            output_field=DecimalField(
                max_digits=16,
                decimal_places=2,
            ),
        ),
    ).order_by(
        "-payment_date",
        "-id",
    )

    paginator = Paginator(payments, 25)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "treasury/sales_payment_list.html",
        {
            "payments": page_obj,
            "page_obj": page_obj,
            "search": search,
            "selected_status": status,
            "selected_method": payment_method,
            "total_objects": total_objects,
            "total_amount": total_amount,
            "total_allocated": total_allocated,
            "total_advances": total_advances,
            "status_choices": SalesPayment.STATUS_CHOICES,
            "payment_method_choices": (
                SalesPayment.PAYMENT_METHOD_CHOICES
            ),
            "can_create": has_company_permission(
                request,
                "treasury.create",
            ),
        },
    )


@login_required
def sales_payment_create(request):
    """
    Registra un cobro de cliente en borrador.

    No contabiliza ni genera asientos contables.
    """
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.create")

    form = SalesPaymentForm(
        request.POST or None,
        company=company,
    )

    if request.method == "POST" and form.is_valid():
        try:
            customer = form.cleaned_data["customer"]
            bank_account = form.cleaned_data.get("bank_account")
            cash_register = form.cleaned_data.get("cash_register")

            if (
                bank_account
                and bank_account.company_id != company.pk
            ):
                raise ValidationError(
                    "La cuenta bancaria no pertenece a la empresa activa."
                )

            if (
                cash_register
                and cash_register.company_id != company.pk
            ):
                raise ValidationError(
                    "La caja no pertenece a la empresa activa."
                )

            payment = create_sales_payment(
                company=company,
                customer=customer,
                payment_date=form.cleaned_data["payment_date"],
                amount=form.cleaned_data["amount"],
                payment_method=form.cleaned_data["payment_method"],
                bank_account=bank_account,
                cash_register=cash_register,
                reference=form.cleaned_data.get("reference", ""),
                notes=form.cleaned_data.get("notes", ""),
                created_by=request.user,
            )

        except ValidationError as exc:
            if hasattr(exc, "message_dict"):
                for field, errors in exc.message_dict.items():
                    for error in errors:
                        form.add_error(field, error)
            else:
                for error in exc.messages:
                    form.add_error(None, error)

        else:
            messages.success(
                request,
                f"El cobro {payment.number} se ha creado "
                "correctamente como borrador.",
            )

            return redirect(
                "treasury:sales_payment_detail",
                payment_id=payment.pk,
            )

    return render(
        request,
        "treasury/sales_payment_form.html",
        {
            "form": form,
            "title": "Nuevo cobro",
            "submit_label": "Guardar cobro",
        },
    )


@login_required
def sales_payment_detail(request, payment_id):
    """
    Muestra el detalle de un cobro de la empresa activa.
    """
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.view")

    payment = get_object_or_404(
        SalesPayment.objects.filter(
            company=company,
        ).select_related(
            "customer",
            "bank_account",
            "cash_register",
            "journal_entry",
            "reversal_entry",
        ).prefetch_related(
            "allocations__due_date__invoice",
            "allocations__application_entry",
        ),
        pk=payment_id,
    )

    allocations = payment.allocations.all().order_by(
        "due_date__due_date",
        "id",
    )

    can_edit = has_company_permission(
        request,
        "treasury.edit",
    )

    return render(
        request,
        "treasury/sales_payment_detail.html",
        {
            "payment": payment,
            "allocations": allocations,
            "allocated_amount": payment.allocated_amount,
            "unallocated_amount": payment.unallocated_amount,
            "can_edit": (
                can_edit
                and payment.status == SalesPayment.STATUS_DRAFT
            ),
            "can_edit_draft": (
                can_edit
                and payment.status == SalesPayment.STATUS_DRAFT
            ),
            "can_post": (
                can_edit
                and payment.status == SalesPayment.STATUS_DRAFT
            ),
            "can_apply_advance": (
                can_edit
                and payment.status == SalesPayment.STATUS_POSTED
                and payment.unallocated_amount > Decimal("0.00")
            ),
        },
    )


# ============================================================
# APLICACIÓN DE COBROS A FACTURAS
# ============================================================

@login_required
def sales_payment_allocate(request, payment_id):
    """
    Permite aplicar un cobro en borrador a vencimientos
    pendientes de facturas contabilizadas del mismo cliente.
    """
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.view")

    payment = get_object_or_404(
        SalesPayment.objects.select_related(
            "customer",
        ).filter(
            company=company,
        ),
        pk=payment_id,
    )

    if payment.status != SalesPayment.STATUS_DRAFT:
        messages.error(
            request,
            "Solo se pueden modificar las aplicaciones "
            "de cobros que estén en borrador.",
        )
        return redirect(
            "treasury:sales_payment_detail",
            payment_id=payment.pk,
        )

    _require_permission(request, "treasury.edit")

    due_dates = _get_customer_due_date_objects(
        company=company,
        customer=payment.customer,
    )

    form = SalesPaymentAllocationForm(
        request.POST or None,
        payment=payment,
        due_dates=due_dates,
    )

    if request.method == "POST" and form.is_valid():
        try:
            allocation = add_payment_allocation(
                payment=payment,
                due_date=form.cleaned_data["due_date"],
                amount=form.cleaned_data["amount"],
            )

        except ValidationError as exc:
            if hasattr(exc, "message_dict"):
                for field, errors in exc.message_dict.items():
                    for error in errors:
                        form.add_error(field, error)
            else:
                for error in exc.messages:
                    form.add_error(None, error)

        else:
            messages.success(
                request,
                f"Se han aplicado {allocation.amount:.2f} € "
                "al vencimiento seleccionado.",
            )

            return redirect(
                "treasury:sales_payment_detail",
                payment_id=payment.pk,
            )

    return render(
        request,
        "treasury/sales_payment_allocations.html",
        {
            "payment": payment,
            "form": form,
            "due_dates": due_dates,
            "unallocated_amount": payment.unallocated_amount,
        },
    )


@login_required
@require_POST
def sales_payment_allocation_remove(
    request,
    payment_id,
    allocation_id,
):
    """
    Retira una aplicación de un cobro en borrador.
    """
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.edit")

    payment = get_object_or_404(
        SalesPayment.objects.filter(
            company=company,
        ),
        pk=payment_id,
    )

    if payment.status != SalesPayment.STATUS_DRAFT:
        messages.error(
            request,
            "No se pueden retirar aplicaciones de un "
            "cobro que no esté en borrador.",
        )
        return redirect(
            "treasury:sales_payment_detail",
            payment_id=payment.pk,
        )

    allocation = get_object_or_404(
        payment.allocations.all(),
        pk=allocation_id,
    )

    try:
        remove_payment_allocation(
            payment=payment,
            allocation=allocation,
        )

    except ValidationError as exc:
        for error in exc.messages:
            messages.error(request, error)

    else:
        messages.success(
            request,
            "La aplicación se ha retirado correctamente. "
            "El importe vuelve a estar disponible en el cobro.",
        )

    return redirect(
        "treasury:sales_payment_detail",
        payment_id=payment.pk,
    )


# ============================================================
# CONTABILIZACIÓN DE COBROS DE CLIENTES
# ============================================================

@login_required
@require_POST
def sales_payment_post(request, payment_id):
    """
    Contabiliza un cobro de cliente.

    El servicio genera el asiento contable y actualiza
    los vencimientos correspondientes.
    """
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.edit")

    payment = get_object_or_404(
        SalesPayment.objects.filter(
            company=company,
        ),
        pk=payment_id,
    )

    if payment.status != SalesPayment.STATUS_DRAFT:
        messages.error(
            request,
            "Solo se pueden contabilizar cobros en borrador.",
        )
        return redirect(
            "treasury:sales_payment_detail",
            payment_id=payment.pk,
        )

    try:
        payment = post_sales_payment(
            payment=payment,
            posted_by=request.user,
        )

    except ValidationError as exc:
        for error in exc.messages:
            messages.error(request, error)

    else:
        messages.success(
            request,
            f"El cobro {payment.number} se ha contabilizado "
            "correctamente. "
            f"Asiento contable: {payment.journal_entry.number}.",
        )

    return redirect(
        "treasury:sales_payment_detail",
        payment_id=payment.pk,
    )


# ============================================================
# APLICACIÓN DE ANTICIPOS DE CLIENTES
# ============================================================

@login_required
def sales_payment_advance_apply(request, payment_id):
    """
    Aplica el saldo no asignado de un cobro contabilizado
    a un vencimiento pendiente del mismo cliente.

    No genera un segundo movimiento bancario.
    """
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.view")

    payment = get_object_or_404(
        SalesPayment.objects.select_related(
            "customer",
            "journal_entry",
        ).filter(
            company=company,
        ),
        pk=payment_id,
    )

    if payment.status != SalesPayment.STATUS_POSTED:
        messages.error(
            request,
            "Solo se pueden aplicar anticipos de cobros contabilizados.",
        )
        return redirect(
            "treasury:sales_payment_detail",
            payment_id=payment.pk,
        )

    if payment.unallocated_amount <= Decimal("0.00"):
        messages.error(
            request,
            "Este cobro no tiene saldo disponible para aplicar.",
        )
        return redirect(
            "treasury:sales_payment_detail",
            payment_id=payment.pk,
        )

    _require_permission(request, "treasury.edit")

    due_dates = _get_customer_due_date_objects(
        company=company,
        customer=payment.customer,
    )

    form = SalesPaymentAllocationForm(
        request.POST or None,
        payment=payment,
        due_dates=due_dates,
    )

    if request.method == "POST" and form.is_valid():
        try:
            allocation = apply_sales_payment_advance(
                payment=payment,
                due_date=form.cleaned_data["due_date"],
                amount=form.cleaned_data["amount"],
            )

        except ValidationError as exc:
            if hasattr(exc, "message_dict"):
                for field, errors in exc.message_dict.items():
                    for error in errors:
                        form.add_error(field, error)
            else:
                for error in exc.messages:
                    form.add_error(None, error)

        else:
            messages.success(
                request,
                f"Se han aplicado {allocation.amount:.2f} € "
                "del anticipo a la factura. "
                "Se ha generado el asiento de aplicación.",
            )

            return redirect(
                "treasury:sales_payment_detail",
                payment_id=payment.pk,
            )

    return render(
        request,
        "treasury/sales_payment_advance.html",
        {
            "payment": payment,
            "form": form,
            "due_dates": due_dates,
            "unallocated_amount": payment.unallocated_amount,
        },
    )


# ============================================================
# VENCIMIENTOS DE CLIENTES
# ============================================================

@login_required
def sales_due_date_list(request):
    """
    Muestra los vencimientos de facturas de venta contabilizadas
    de la empresa activa.

    Por defecto muestra únicamente los vencimientos pendientes.
    """
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.view")

    due_dates = (
        SalesDueDate.objects
        .filter(
            company=company,
            invoice__document_type="invoice",
            invoice__status="posted",
        )
        .select_related(
            "invoice",
            "invoice__customer",
        )
        .annotate(
            calculated_pending_amount=ExpressionWrapper(
                F("amount") - F("amount_paid"),
                output_field=DecimalField(
                    max_digits=16,
                    decimal_places=2,
                ),
            ),
        )
    )

    search = request.GET.get("q", "").strip()
    status = request.GET.get("status", "pending").strip()

    valid_statuses = {"pending", "partial", "paid", "all"}

    if status not in valid_statuses:
        status = "pending"

    if search:
        due_dates = due_dates.filter(
            Q(invoice__number__icontains=search)
            | Q(invoice__customer__code__icontains=search)
            | Q(invoice__customer__name__icontains=search)
            | Q(invoice__customer__legal_name__icontains=search)
            | Q(invoice__customer__trade_name__icontains=search)
        )

    if status == "pending":
        due_dates = due_dates.filter(
            amount_paid=Decimal("0.00"),
        )
    elif status == "partial":
        due_dates = due_dates.filter(
            amount_paid__gt=Decimal("0.00"),
            amount_paid__lt=F("amount"),
        )
    elif status == "paid":
        due_dates = due_dates.filter(
            amount_paid__gte=F("amount"),
        )

    total_objects = due_dates.count()

    totals = due_dates.aggregate(
        total_amount=Coalesce(
            Sum("amount"),
            Value(Decimal("0.00")),
            output_field=DecimalField(
                max_digits=16,
                decimal_places=2,
            ),
        ),
        total_paid=Coalesce(
            Sum("amount_paid"),
            Value(Decimal("0.00")),
            output_field=DecimalField(
                max_digits=16,
                decimal_places=2,
            ),
        ),
        total_pending=Coalesce(
            Sum("calculated_pending_amount"),
            Value(Decimal("0.00")),
            output_field=DecimalField(
                max_digits=16,
                decimal_places=2,
            ),
        ),
    )

    overdue_count = due_dates.filter(
        due_date__lt=timezone.localdate(),
        calculated_pending_amount__gt=Decimal("0.00"),
    ).count()

    due_dates = due_dates.order_by(
        "due_date",
        "invoice__number",
        "installment_number",
    )

    paginator = Paginator(due_dates, 25)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "treasury/sales_due_date_list.html",
        {
            "due_dates": page_obj,
            "page_obj": page_obj,
            "search": search,
            "selected_status": status,
            "status_choices": (
                ("pending", "Pendientes"),
                ("partial", "Parcialmente cobrados"),
                ("paid", "Cobrados"),
                ("all", "Todos"),
            ),
            "total_objects": total_objects,
            "total_amount": totals["total_amount"],
            "total_paid": totals["total_paid"],
            "total_pending": totals["total_pending"],
            "overdue_count": overdue_count,
        },
    )


# ============================================================
# PAGOS A PROVEEDORES
# ============================================================

def _get_supplier_due_date_objects(company, supplier):
    """
    Obtiene los vencimientos pendientes de un proveedor.

    El servicio devuelve diccionarios con due_date y
    available_amount. Aquí extraemos los objetos para
    utilizarlos en los formularios.
    """
    available_due_dates = get_supplier_unpaid_due_dates(
        company=company,
        supplier=supplier,
    )

    return [
        item["due_date"]
        for item in available_due_dates
        if item.get("due_date") is not None
    ]


@login_required
def purchase_payment_list(request):
    """
    Listado de pagos a proveedores de la empresa activa.
    """
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.view")

    payments = PurchasePayment.objects.filter(
        company=company,
    ).select_related(
        "supplier",
        "bank_account",
        "cash_register",
    )

    search = request.GET.get("q", "").strip()
    status = request.GET.get("status", "all").strip()
    payment_method = request.GET.get("method", "all").strip()

    valid_statuses = {
        value for value, label in PurchasePayment.STATUS_CHOICES
    }
    valid_methods = {
        value
        for value, label in PurchasePayment.PAYMENT_METHOD_CHOICES
    }

    if search:
        payments = payments.filter(
            Q(number__icontains=search)
            | Q(reference__icontains=search)
            | Q(supplier__code__icontains=search)
            | Q(supplier__name__icontains=search)
            | Q(supplier__legal_name__icontains=search)
            | Q(supplier__trade_name__icontains=search)
        )

    if status in valid_statuses:
        payments = payments.filter(status=status)
    else:
        status = "all"

    if payment_method in valid_methods:
        payments = payments.filter(payment_method=payment_method)
    else:
        payment_method = "all"

    total_objects = payments.count()

    total_amount = payments.aggregate(
        total=Coalesce(
            Sum("amount"),
            Value(Decimal("0.00")),
            output_field=DecimalField(
                max_digits=16,
                decimal_places=2,
            ),
        )
    )["total"]

    total_allocated = payments.aggregate(
        total=Coalesce(
            Sum("allocations__amount"),
            Value(Decimal("0.00")),
            output_field=DecimalField(
                max_digits=16,
                decimal_places=2,
            ),
        )
    )["total"]

    posted_payments = payments.filter(
        status=PurchasePayment.STATUS_POSTED,
    ).annotate(
        allocated_total=Coalesce(
            Sum("allocations__amount"),
            Value(Decimal("0.00")),
            output_field=DecimalField(
                max_digits=16,
                decimal_places=2,
            ),
        ),
    ).annotate(
        unallocated_total=ExpressionWrapper(
            F("amount") - F("allocated_total"),
            output_field=DecimalField(
                max_digits=16,
                decimal_places=2,
            ),
        ),
    )

    total_advances = posted_payments.aggregate(
        total=Coalesce(
            Sum("unallocated_total"),
            Value(Decimal("0.00")),
            output_field=DecimalField(
                max_digits=16,
                decimal_places=2,
            ),
        )
    )["total"]

    payments = payments.annotate(
        allocated_total=Coalesce(
            Sum("allocations__amount"),
            Value(Decimal("0.00")),
            output_field=DecimalField(
                max_digits=16,
                decimal_places=2,
            ),
        ),
    ).annotate(
        unallocated_total=ExpressionWrapper(
            F("amount") - F("allocated_total"),
            output_field=DecimalField(
                max_digits=16,
                decimal_places=2,
            ),
        ),
    ).order_by(
        "-payment_date",
        "-id",
    )

    paginator = Paginator(payments, 25)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "treasury/purchase_payment_list.html",
        {
            "payments": page_obj,
            "page_obj": page_obj,
            "search": search,
            "selected_status": status,
            "selected_method": payment_method,
            "total_objects": total_objects,
            "total_amount": total_amount,
            "total_allocated": total_allocated,
            "total_advances": total_advances,
            "status_choices": PurchasePayment.STATUS_CHOICES,
            "payment_method_choices": (
                PurchasePayment.PAYMENT_METHOD_CHOICES
            ),
            "can_create": has_company_permission(
                request,
                "treasury.create",
            ),
        },
    )


@login_required
def purchase_payment_create(request):
    """
    Crea un pago a proveedor en estado borrador.
    """
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.create")

    form = PurchasePaymentForm(
        request.POST or None,
        company=company,
    )

    if request.method == "POST" and form.is_valid():
        try:
            payment = create_purchase_payment(
                company=company,
                supplier=form.cleaned_data["supplier"],
                payment_date=form.cleaned_data["payment_date"],
                amount=form.cleaned_data["amount"],
                payment_method=form.cleaned_data["payment_method"],
                bank_account=form.cleaned_data.get("bank_account"),
                cash_register=form.cleaned_data.get("cash_register"),
                reference=form.cleaned_data.get("reference", ""),
                notes=form.cleaned_data.get("notes", ""),
                created_by=request.user,
            )

        except ValidationError as exc:
            if hasattr(exc, "message_dict"):
                for field, errors in exc.message_dict.items():
                    for error in errors:
                        form.add_error(field, error)
            else:
                for error in exc.messages:
                    form.add_error(None, error)

        else:
            messages.success(
                request,
                f"El pago {payment.number} se ha creado "
                "correctamente como borrador.",
            )

            return redirect(
                "treasury:purchase_payment_detail",
                payment_id=payment.pk,
            )

    return render(
        request,
        "treasury/purchase_payment_form.html",
        {
            "form": form,
            "title": "Nuevo pago a proveedor",
            "submit_label": "Guardar pago",
        },
    )


@login_required
def purchase_payment_detail(request, payment_id):
    """
    Detalle de un pago a proveedor.

    Permite aplicar anticipos de pagos contabilizados
    cuando el usuario tiene permiso de edición.
    """
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.view")

    payment = get_object_or_404(
        PurchasePayment.objects.filter(
            company=company,
        ).select_related(
            "supplier",
            "bank_account",
            "cash_register",
            "journal_entry",
            "reversal_entry",
        ).prefetch_related(
            "allocations__due_date__invoice",
            "allocations__application_entry",
        ),
        pk=payment_id,
    )

    allocations = payment.allocations.all().order_by(
        "due_date__due_date",
        "id",
    )

    can_edit = has_company_permission(
        request,
        "treasury.edit",
    )

    return render(
        request,
        "treasury/purchase_payment_detail.html",
        {
            "payment": payment,
            "allocations": allocations,
            "allocated_amount": payment.allocated_amount,
            "unallocated_amount": payment.unallocated_amount,
            "can_edit": can_edit,
            "can_edit_draft": (
                can_edit
                and payment.status == PurchasePayment.STATUS_DRAFT
            ),
            "can_apply_advance": (
                can_edit
                and payment.status == PurchasePayment.STATUS_POSTED
                and payment.unallocated_amount > Decimal("0.00")
            ),
        },
    )


# ============================================================
# APLICACIÓN DE PAGOS A FACTURAS DE COMPRA
# ============================================================

@login_required
def purchase_payment_allocate(request, payment_id):
    """
    Añade una aplicación a un pago en borrador.
    """
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.view")

    payment = get_object_or_404(
        PurchasePayment.objects.select_related(
            "supplier",
        ).filter(
            company=company,
        ),
        pk=payment_id,
    )

    if payment.status != PurchasePayment.STATUS_DRAFT:
        messages.error(
            request,
            "Solo se pueden modificar las aplicaciones "
            "de pagos que estén en borrador.",
        )
        return redirect(
            "treasury:purchase_payment_detail",
            payment_id=payment.pk,
        )

    _require_permission(request, "treasury.edit")

    due_dates = _get_supplier_due_date_objects(
        company=company,
        supplier=payment.supplier,
    )

    form = PurchasePaymentAllocationForm(
        request.POST or None,
        payment=payment,
        due_dates=due_dates,
    )

    if request.method == "POST" and form.is_valid():
        try:
            allocation = add_purchase_payment_allocation(
                payment=payment,
                due_date=form.cleaned_data["due_date"],
                amount=form.cleaned_data["amount"],
            )

        except ValidationError as exc:
            if hasattr(exc, "message_dict"):
                for field, errors in exc.message_dict.items():
                    for error in errors:
                        form.add_error(field, error)
            else:
                for error in exc.messages:
                    form.add_error(None, error)

        else:
            messages.success(
                request,
                f"Se han asignado {allocation.amount:.2f} € "
                "al vencimiento seleccionado.",
            )

            return redirect(
                "treasury:purchase_payment_detail",
                payment_id=payment.pk,
            )

    return render(
        request,
        "treasury/purchase_payment_allocations.html",
        {
            "payment": payment,
            "form": form,
            "due_dates": due_dates,
            "unallocated_amount": payment.unallocated_amount,
        },
    )


@login_required
@require_POST
def purchase_payment_allocation_remove(
    request,
    payment_id,
    allocation_id,
):
    """
    Elimina una aplicación de un pago en borrador.
    """
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.edit")

    payment = get_object_or_404(
        PurchasePayment.objects.filter(
            company=company,
        ),
        pk=payment_id,
    )

    if payment.status != PurchasePayment.STATUS_DRAFT:
        messages.error(
            request,
            "No se pueden retirar aplicaciones de un "
            "pago que no esté en borrador.",
        )
        return redirect(
            "treasury:purchase_payment_detail",
            payment_id=payment.pk,
        )

    allocation = get_object_or_404(
        payment.allocations.all(),
        pk=allocation_id,
    )

    try:
        remove_purchase_payment_allocation(
            allocation=allocation,
        )

    except ValidationError as exc:
        for error in exc.messages:
            messages.error(request, error)

    else:
        messages.success(
            request,
            "La aplicación se ha retirado correctamente. "
            "El importe vuelve a estar disponible en el pago.",
        )

    return redirect(
        "treasury:purchase_payment_detail",
        payment_id=payment.pk,
    )


# ============================================================
# CONTABILIZACIÓN DE PAGOS A PROVEEDORES
# ============================================================

@login_required
@require_POST
def purchase_payment_post(request, payment_id):
    """
    Contabiliza un pago a proveedor.

    El servicio genera el asiento contable y actualiza
    los vencimientos correspondientes.
    """
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.edit")

    payment = get_object_or_404(
        PurchasePayment.objects.filter(
            company=company,
        ),
        pk=payment_id,
    )

    if payment.status != PurchasePayment.STATUS_DRAFT:
        messages.error(
            request,
            "Solo se pueden contabilizar pagos en borrador.",
        )
        return redirect(
            "treasury:purchase_payment_detail",
            payment_id=payment.pk,
        )

    try:
        payment = post_purchase_payment(
            payment=payment,
            posted_by=request.user,
        )

    except ValidationError as exc:
        for error in exc.messages:
            messages.error(request, error)

    else:
        messages.success(
            request,
            f"El pago {payment.number} se ha contabilizado "
            "correctamente. "
            f"Asiento contable: {payment.journal_entry.number}.",
        )

    return redirect(
        "treasury:purchase_payment_detail",
        payment_id=payment.pk,
    )


# ============================================================
# APLICACIÓN DE ANTICIPOS A PROVEEDORES
# ============================================================

@login_required
def purchase_payment_advance_apply(request, payment_id):
    """
    Aplica el saldo no asignado de un pago contabilizado
    a un vencimiento pendiente del mismo proveedor.

    No genera un segundo movimiento bancario.
    """
    if not getattr(request, "current_company", None):
        return render(request, "core/no_company.html")

    company = _active_company(request)
    _require_permission(request, "treasury.view")

    payment = get_object_or_404(
        PurchasePayment.objects.select_related(
            "supplier",
            "journal_entry",
        ).filter(
            company=company,
        ),
        pk=payment_id,
    )

    if payment.status != PurchasePayment.STATUS_POSTED:
        messages.error(
            request,
            "Solo se pueden aplicar anticipos de pagos contabilizados.",
        )
        return redirect(
            "treasury:purchase_payment_detail",
            payment_id=payment.pk,
        )

    if payment.unallocated_amount <= Decimal("0.00"):
        messages.error(
            request,
            "Este pago no tiene saldo disponible para aplicar.",
        )
        return redirect(
            "treasury:purchase_payment_detail",
            payment_id=payment.pk,
        )

    _require_permission(request, "treasury.edit")

    due_dates = _get_supplier_due_date_objects(
        company=company,
        supplier=payment.supplier,
    )

    form = PurchasePaymentAllocationForm(
        request.POST or None,
        payment=payment,
        due_dates=due_dates,
    )

    if request.method == "POST" and form.is_valid():
        try:
            allocation = apply_purchase_payment_advance(
                payment=payment,
                due_date=form.cleaned_data["due_date"],
                amount=form.cleaned_data["amount"],
            )

        except ValidationError as exc:
            if hasattr(exc, "message_dict"):
                for field, errors in exc.message_dict.items():
                    for error in errors:
                        form.add_error(field, error)
            else:
                for error in exc.messages:
                    form.add_error(None, error)

        else:
            messages.success(
                request,
                f"Se han aplicado {allocation.amount:.2f} € "
                "del anticipo a la factura. "
                "Se ha generado el asiento de aplicación.",
            )

            return redirect(
                "treasury:purchase_payment_detail",
                payment_id=payment.pk,
            )

    return render(
        request,
        "treasury/purchase_payment_advance.html",
        {
            "payment": payment,
            "form": form,
            "due_dates": due_dates,
            "unallocated_amount": payment.unallocated_amount,
        },
    )
