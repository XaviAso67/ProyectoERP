
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, render, redirect
from django.views.decorators.http import require_POST

from .forms import (
    AccountUserCreationForm,
    AccountUserUpdateForm,
    CompanyMembershipForm,
)
from .models import (
    CompanyMembership,
    CompanyMembershipGroup,
)


User = get_user_model()


# ============================================================
# FUNCIONES AUXILIARES
# ============================================================

def _get_company_membership(request):
    """
    Devuelve la membresía de la empresa activa.
    """

    company = getattr(request, "current_company", None)
    membership = getattr(request, "company_membership", None)

    if not company or not membership:
        raise PermissionDenied(
            "Debes seleccionar una empresa para acceder "
            "a esta sección."
        )

    if not membership.active or not company.active:
        raise PermissionDenied(
            "No tienes acceso activo a esta empresa."
        )

    return company, membership


def _require_company_admin(request):
    """
    Comprueba que el usuario puede administrar usuarios
    de la empresa activa.

    Durante la transición se admite el rol admin.
    La comprobación central de grupos y permisos se incorporará
    en la siguiente fase.
    """

    company, membership = _get_company_membership(request)

    if (
        not request.user.is_superuser
        and not request.user.is_general_admin
        and membership.role != "admin"
    ):
        raise PermissionDenied(
            "No tienes permisos para administrar usuarios "
            "de esta empresa."
        )

    return company, membership


def _get_company_user_membership(company, user_id):
    """
    Obtiene un usuario únicamente si tiene una membresía
    en la empresa indicada.
    """

    return get_object_or_404(
        CompanyMembership.objects.select_related("user", "company"),
        company=company,
        user_id=user_id,
    )


def _is_own_membership(membership, current_membership):
    """
    Comprueba si se está intentando modificar la propia
    membresía del usuario conectado.
    """

    return membership.pk == current_membership.pk


def _sync_membership_groups(
    membership,
    company,
    selected_groups,
    protect_admin_group=False,
):
    """
    Sincroniza los grupos activos de una membresía.

    - Solo admite grupos de la empresa indicada.
    - Conserva asignaciones de grupos que estén desactivados.
    - Si se solicita, conserva el grupo admin ya asignado.
    """

    selected_groups = list(selected_groups)

    selected_ids = {
        group.pk
        for group in selected_groups
    }

    if protect_admin_group:
        current_admin_ids = set(
            CompanyMembershipGroup.objects.filter(
                membership=membership,
                group__company=company,
                group__code="admin",
            ).values_list("group_id", flat=True)
        )

        selected_ids.update(current_admin_ids)

    # Solo se eliminan asignaciones de grupos actualmente activos.
    # Las asignaciones de grupos desactivados se conservan.
    active_assignments = CompanyMembershipGroup.objects.filter(
        membership=membership,
        group__company=company,
        group__active=True,
    )

    active_assignments.exclude(
        group_id__in=selected_ids,
    ).delete()

    # Crear las asignaciones seleccionadas que todavía no existan.
    for group in selected_groups:
        if group.company_id != company.pk or not group.active:
            raise PermissionDenied(
                "Se ha intentado asignar un grupo que no pertenece "
                "a la empresa activa o que está desactivado."
            )

        CompanyMembershipGroup.objects.get_or_create(
            membership=membership,
            group=group,
        )


# ============================================================
# SELECCIÓN DE EMPRESA
# ============================================================

@login_required
def company_list(request):
    memberships = request.user.company_memberships.select_related(
        "company"
    ).filter(
        active=True,
        company__active=True,
    )

    return render(
        request,
        "accounts/company_list.html",
        {"memberships": memberships},
    )


@login_required
@require_POST
def company_select(request, company_id):
    membership = request.user.company_memberships.filter(
        company_id=company_id,
        active=True,
        company__active=True,
    ).first()

    if (
        not membership
        and not request.user.is_superuser
        and not request.user.is_general_admin
    ):
        return redirect("company_list")

    if membership:
        request.session["active_company_id"] = membership.company_id
        messages.success(
            request,
            f"Has entrado en {membership.company.name}.",
        )

    return redirect("dashboard")


@login_required
@require_POST
def company_exit(request):
    """
    Sale de la empresa activa sin cerrar la sesión.
    No modifica ni elimina datos de la empresa.
    """

    request.session.pop("active_company_id", None)

    messages.success(
        request,
        "Has salido de la empresa activa.",
    )

    return redirect("company_list")


# ============================================================
# LISTADO DE USUARIOS DE LA EMPRESA
# ============================================================

@login_required
def user_list(request):
    company, current_membership = _require_company_admin(request)

    memberships = (
        CompanyMembership.objects
        .filter(company=company)
        .select_related("user", "company")
        .prefetch_related("groups")
        .order_by("user__username")
    )

    search = request.GET.get("q", "").strip()
    status = request.GET.get("status", "").strip()

    if search:
        memberships = memberships.filter(
            Q(user__username__icontains=search)
            | Q(user__first_name__icontains=search)
            | Q(user__last_name__icontains=search)
            | Q(user__email__icontains=search)
        )

    if status == "active":
        memberships = memberships.filter(
            active=True,
            user__active=True,
            user__is_active=True,
        )
    elif status == "inactive":
        memberships = memberships.filter(
            Q(active=False)
            | Q(user__active=False)
            | Q(user__is_active=False)
        )

    return render(
        request,
        "accounts/user_list.html",
        {
            "memberships": memberships,
            "search": search,
            "status": status,
            "company": company,
        },
    )


# ============================================================
# CREAR USUARIO Y MEMBRESÍA
# ============================================================

@login_required
def user_create(request):
    company, current_membership = _require_company_admin(request)

    if request.method == "POST":
        form = AccountUserCreationForm(
            request.POST,
            company=company,
        )

        if form.is_valid():
            with transaction.atomic():
                user = form.save(commit=False)
                user.active = True
                user.is_active = True
                user.is_general_admin = False
                user.is_staff = False
                user.is_superuser = False
                user.save()

                membership = CompanyMembership.objects.create(
                    user=user,
                    company=company,
                    role="user",
                    active=True,
                )

                _sync_membership_groups(
                    membership=membership,
                    company=company,
                    selected_groups=form.cleaned_data["groups"],
                )

            messages.success(
                request,
                f"El usuario {user.username} se ha creado correctamente "
                "y sus grupos han sido asignados.",
            )

            return redirect("accounts:user_list")

    else:
        form = AccountUserCreationForm(company=company)

    return render(
        request,
        "accounts/user_form.html",
        {
            "form": form,
            "title": "Crear usuario",
            "company": company,
        },
    )


# ============================================================
# EDITAR DATOS Y GRUPOS DEL USUARIO
# ============================================================

@login_required
def user_edit(request, user_id):
    company, current_membership = _require_company_admin(request)

    membership = _get_company_user_membership(
        company,
        user_id,
    )

    user = membership.user
    editing_own_membership = _is_own_membership(
        membership,
        current_membership,
    )

    if request.method == "POST":
        form = AccountUserUpdateForm(
            request.POST,
            instance=user,
            company=company,
            membership=membership,
        )

        if form.is_valid():
            with transaction.atomic():
                form.save()

                _sync_membership_groups(
                    membership=membership,
                    company=company,
                    selected_groups=form.cleaned_data["groups"],
                    protect_admin_group=editing_own_membership,
                )

            messages.success(
                request,
                f"Los datos y grupos de {user.username} "
                "se han actualizado.",
            )

            return redirect("accounts:user_list")

    else:
        form = AccountUserUpdateForm(
            instance=user,
            company=company,
            membership=membership,
        )

    has_admin_group = membership.group_assignments.filter(
        group__company=company,
        group__code="admin",
        group__active=True,
    ).exists()

    return render(
        request,
        "accounts/user_form.html",
        {
            "form": form,
            "title": "Editar usuario",
            "company": company,
            "membership": membership,
            "editing": True,
            "editing_own_membership": editing_own_membership,
            "has_admin_group": has_admin_group,
        },
    )


# ============================================================
# EDITAR MEMBRESÍA Y ROL EN LA EMPRESA
# ============================================================

@login_required
def user_membership_edit(request, user_id):
    company, current_membership = _require_company_admin(request)

    membership = _get_company_user_membership(
        company,
        user_id,
    )

    # No permitir que el administrador modifique su propia
    # membresía, rol o acceso a la empresa.
    if _is_own_membership(membership, current_membership):
        messages.error(
            request,
            "No puedes modificar tu propio rol ni tu acceso "
            "a esta empresa desde esta pantalla.",
        )
        return redirect("accounts:user_list")

    if request.method == "POST":
        form = CompanyMembershipForm(
            request.POST,
            instance=membership,
        )

        if form.is_valid():
            form.save()

            messages.success(
                request,
                f"El acceso de {membership.user.username} "
                "a esta empresa se ha actualizado.",
            )

            return redirect("accounts:user_list")

    else:
        form = CompanyMembershipForm(instance=membership)

    return render(
        request,
        "accounts/user_membership_form.html",
        {
            "form": form,
            "membership": membership,
            "company": company,
        },
    )


# ============================================================
# ACTIVAR / DESACTIVAR ACCESO A LA EMPRESA
# ============================================================

@login_required
@require_POST
def user_toggle_active(request, user_id):
    company, current_membership = _require_company_admin(request)

    membership = _get_company_user_membership(
        company,
        user_id,
    )

    # No permitir desactivar la propia membresía.
    if _is_own_membership(membership, current_membership):
        messages.error(
            request,
            "No puedes desactivar tu propia membresía "
            "desde esta pantalla.",
        )
        return redirect("accounts:user_list")

    membership.active = not membership.active
    membership.save(update_fields=["active"])

    if membership.active:
        messages.success(
            request,
            f"Se ha activado el acceso de "
            f"{membership.user.username} a esta empresa.",
        )
    else:
        messages.success(
            request,
            f"Se ha desactivado el acceso de "
            f"{membership.user.username} a esta empresa.",
        )

    return redirect("accounts:user_list")


# ============================================================
# DETALLE DE USUARIO EN LA EMPRESA
# ============================================================

@login_required
def user_detail(request, user_id):
    company, current_membership = _require_company_admin(request)

    membership = _get_company_user_membership(
        company,
        user_id,
    )

    assigned_groups = (
        CompanyMembershipGroup.objects
        .filter(membership=membership)
        .select_related("group")
        .order_by("group__name")
    )

    return render(
        request,
        "accounts/user_detail.html",
        {
            "company": company,
            "membership": membership,
            "user_account": membership.user,
            "assigned_groups": assigned_groups,
        },
    )
