
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q, Count
from django.shortcuts import get_object_or_404, render, redirect
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from .forms import CompanyGroupForm
from .models import CompanyGroup, CompanyGroupPermission


COMPANY_PERMISSION_OPTIONS = [
    ("contacts.view", "Contactos", "Consultar contactos."),
    ("catalog.view", "Catálogo", "Consultar productos."),
    ("catalog.edit", "Catálogo", "Crear y modificar productos."),
    ("sales.view", "Ventas", "Consultar documentos de venta."),
    ("sales.create", "Ventas", "Crear documentos de venta."),
    ("sales.edit", "Ventas", "Modificar documentos de venta."),
    ("sales.confirm", "Ventas", "Confirmar pedidos de venta."),
    ("sales.deliver", "Ventas", "Gestionar entregas y albaranes."),
    ("sales.invoice", "Ventas", "Crear y gestionar facturas de venta."),
    ("purchases.view", "Compras", "Consultar documentos de compra."),
    ("purchases.create", "Compras", "Crear documentos de compra."),
    ("purchases.edit", "Compras", "Modificar documentos de compra."),
    ("purchases.confirm", "Compras", "Confirmar pedidos de compra."),
    ("purchases.receive", "Compras", "Gestionar recepciones."),
    ("purchases.invoice", "Compras", "Crear y gestionar facturas de compra."),
    ("accounting.view", "Contabilidad", "Consultar contabilidad y asientos."),
    ("accounting.create", "Contabilidad", "Crear asientos."),
    ("accounting.edit", "Contabilidad", "Modificar asientos."),
    ("accounting.post", "Contabilidad", "Contabilizar asientos."),
    ("accounting.accounts.view", "Contabilidad", "Consultar el plan contable."),
    ("reports.view", "Informes", "Consultar informes."),
    ("inventory.view", "Inventario", "Consultar existencias y movimientos."),
    ("inventory.move", "Inventario", "Registrar movimientos de inventario."),
    ("inventory.adjust", "Inventario", "Realizar ajustes de inventario."),
    ("treasury.view", "Tesorería", "Consultar tesorería."),
    ("treasury.create", "Tesorería", "Crear cobros y pagos."),
    ("treasury.edit", "Tesorería", "Modificar operaciones de tesorería."),
    ("treasury.reconcile", "Tesorería", "Realizar conciliaciones."),

    # Plantillas de documentos
    (
        "documents.templates.view",
        "Plantillas de documentos",
        "Consultar y utilizar plantillas de documentos.",
    ),
    (
        "documents.templates.edit",
        "Plantillas de documentos",
        "Crear, modificar, activar y eliminar plantillas.",
    ),
]


def _require_company_admin(request):
    company = getattr(request, "current_company", None)
    membership = getattr(request, "company_membership", None)

    if not company or not membership:
        raise PermissionDenied(
            "Debes seleccionar una empresa para acceder a esta sección."
        )

    if not membership.active or not company.active:
        raise PermissionDenied(
            "No tienes acceso activo a esta empresa."
        )

    if (
        not request.user.is_superuser
        and not request.user.is_general_admin
        and membership.role != "admin"
    ):
        raise PermissionDenied(
            "No tienes permisos para administrar esta empresa."
        )

    return company, membership


def _permission_options(selected_permissions=None):
    selected_permissions = selected_permissions or set()

    return [
        {
            "code": code,
            "module": module,
            "description": description,
            "selected": (
                code in selected_permissions
                or "*" in selected_permissions
            ),
        }
        for code, module, description in COMPANY_PERMISSION_OPTIONS
    ]


def _get_company_group(company, group_id):
    return get_object_or_404(
        CompanyGroup,
        company=company,
        pk=group_id,
    )


def _generate_company_group_code(company, name):
    base_code = slugify(name)[:85] or "grupo"
    code = base_code
    suffix = 2

    while CompanyGroup.objects.filter(
        company=company,
        code=code,
    ).exists():
        code = f"{base_code}-{suffix}"
        suffix += 1

    return code


def _save_group_permissions(group, permission_codes):
    valid_codes = {
        code
        for code, _module, _description in COMPANY_PERMISSION_OPTIONS
    }

    selected_codes = set(permission_codes)

    if not selected_codes.issubset(valid_codes):
        return False

    CompanyGroupPermission.objects.filter(
        group=group
    ).exclude(
        permission_code__in=selected_codes
    ).delete()

    for permission_code in selected_codes:
        CompanyGroupPermission.objects.get_or_create(
            group=group,
            permission_code=permission_code,
        )

    return True


@login_required
def group_list(request):
    company, current_membership = _require_company_admin(request)

    groups = (
        CompanyGroup.objects
        .filter(company=company)
        .annotate(
            member_count=Count("membership_assignments")
        )
        .order_by("-is_system", "name")
    )

    search = request.GET.get("q", "").strip()

    if search:
        groups = groups.filter(
            Q(name__icontains=search)
            | Q(description__icontains=search)
            | Q(code__icontains=search)
        )

    return render(
        request,
        "accounts/group_list.html",
        {
            "company": company,
            "groups": groups,
            "search": search,
        },
    )


@login_required
def group_create(request):
    company, current_membership = _require_company_admin(request)

    if request.method == "POST":
        form = CompanyGroupForm(
            request.POST,
            company=company,
        )

        selected_permissions = set(
            request.POST.getlist("permissions")
        )

        if form.is_valid():
            valid_codes = {
                code
                for code, _module, _description
                in COMPANY_PERMISSION_OPTIONS
            }

            if not selected_permissions.issubset(valid_codes):
                form.add_error(
                    None,
                    "La selección contiene permisos no válidos.",
                )
            else:
                with transaction.atomic():
                    group = form.save(commit=False)
                    group.company = company
                    group.code = _generate_company_group_code(
                        company,
                        group.name,
                    )
                    group.is_system = False
                    group.active = True
                    group.save()

                    _save_group_permissions(
                        group,
                        selected_permissions,
                    )

                messages.success(
                    request,
                    f"El grupo {group.name} se ha creado correctamente.",
                )

                return redirect("accounts:group_list")

    else:
        form = CompanyGroupForm(company=company)
        selected_permissions = set()

    return render(
        request,
        "accounts/group_form.html",
        {
            "form": form,
            "company": company,
            "title": "Crear grupo",
            "permission_options": _permission_options(
                selected_permissions
            ),
            "selected_permissions": selected_permissions,
            "editing": False,
            "admin_group": False,
        },
    )


@login_required
def group_edit(request, group_id):
    company, current_membership = _require_company_admin(request)

    group = _get_company_group(company, group_id)
    admin_group = group.code == "admin"

    current_permissions = set(
        group.group_permissions.values_list(
            "permission_code",
            flat=True,
        )
    )

    if request.method == "POST":
        form = CompanyGroupForm(
            request.POST,
            instance=group,
            company=company,
        )

        selected_permissions = set(
            request.POST.getlist("permissions")
        )

        if form.is_valid():
            if not admin_group:
                valid_codes = {
                    code
                    for code, _module, _description
                    in COMPANY_PERMISSION_OPTIONS
                }

                if not selected_permissions.issubset(valid_codes):
                    form.add_error(
                        None,
                        "La selección contiene permisos no válidos.",
                    )
                else:
                    with transaction.atomic():
                        form.save()
                        _save_group_permissions(
                            group,
                            selected_permissions,
                        )

                    messages.success(
                        request,
                        f"El grupo {group.name} se ha actualizado.",
                    )

                    return redirect("accounts:group_list")

            else:
                form.save()

                messages.success(
                    request,
                    "Se han actualizado los datos del grupo "
                    "Administrador de empresa. Sus permisos "
                    "completos se han conservado.",
                )

                return redirect("accounts:group_list")

    else:
        form = CompanyGroupForm(
            instance=group,
            company=company,
        )
        selected_permissions = current_permissions

    assigned_count = group.membership_assignments.count()

    return render(
        request,
        "accounts/group_form.html",
        {
            "form": form,
            "company": company,
            "group": group,
            "title": "Editar grupo",
            "permission_options": _permission_options(
                selected_permissions
            ),
            "selected_permissions": selected_permissions,
            "editing": True,
            "admin_group": admin_group,
            "assigned_count": assigned_count,
        },
    )


@login_required
@require_POST
def group_toggle_active(request, group_id):
    company, current_membership = _require_company_admin(request)

    group = _get_company_group(company, group_id)

    if group.code == "admin":
        messages.error(
            request,
            "No se puede desactivar el grupo Administrador "
            "de empresa.",
        )
        return redirect("accounts:group_list")

    group.active = not group.active
    group.save(update_fields=["active"])

    if group.active:
        messages.success(
            request,
            f"El grupo {group.name} se ha activado.",
        )
    else:
        messages.success(
            request,
            f"El grupo {group.name} se ha desactivado. "
            "Se conservan sus asignaciones e histórico.",
        )

    return redirect("accounts:group_list")
