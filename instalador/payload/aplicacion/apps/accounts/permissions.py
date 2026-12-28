
from functools import wraps

from django.core.exceptions import PermissionDenied


def get_active_company_membership(request):
    """
    Obtiene y valida la membresía de la empresa activa.
    """
    company = getattr(request, "current_company", None)
    membership = getattr(request, "company_membership", None)

    if not company or not membership:
        return None

    user = request.user

    if not user.is_authenticated:
        return None

    if not user.is_active or not user.active:
        return None

    if not company.active or not membership.active:
        return None

    if membership.user_id != user.pk:
        return None

    if membership.company_id != company.pk:
        return None

    return membership


def get_company_permissions(request):
    """
    Devuelve los permisos efectivos del usuario
    en la empresa activa.
    """
    user = request.user

    if not user.is_authenticated:
        return set()

    membership = get_active_company_membership(request)

    if membership is None:
        return set()

    if user.is_superuser or user.is_general_admin:
        return {"*"}

    assignments = (
        membership.group_assignments
        .filter(
            group__company_id=membership.company_id,
            group__active=True,
        )
        .values_list(
            "group__group_permissions__permission_code",
            flat=True,
        )
    )

    return {
        permission
        for permission in assignments
        if permission
    }


def has_company_permission(request, permission_code):
    """
    Comprueba un permiso concreto.
    """
    if not permission_code:
        return False

    permissions = get_company_permissions(request)

    return (
        "*" in permissions
        or permission_code in permissions
    )


def has_any_company_permission(request, permission_codes):
    """
    Comprueba si tiene al menos uno de los permisos.
    """
    permissions = get_company_permissions(request)

    if "*" in permissions:
        return True

    return bool(permissions.intersection(permission_codes))


def has_all_company_permissions(request, permission_codes):
    """
    Comprueba si tiene todos los permisos.
    """
    permissions = get_company_permissions(request)

    if "*" in permissions:
        return True

    return set(permission_codes).issubset(permissions)


def require_company_permission(permission_code):
    """
    Decorador para proteger una vista con un permiso.
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not has_company_permission(
                request,
                permission_code,
            ):
                raise PermissionDenied(
                    "No tienes permiso para realizar "
                    "esta operación en la empresa activa."
                )

            return view_func(request, *args, **kwargs)

        return wrapper

    return decorator


def require_any_company_permission(*permission_codes):
    """
    Decorador que permite acceder si tiene cualquiera
    de los permisos indicados.
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not has_any_company_permission(
                request,
                permission_codes,
            ):
                raise PermissionDenied(
                    "No tienes permisos suficientes "
                    "para acceder a esta sección."
                )

            return view_func(request, *args, **kwargs)

        return wrapper

    return decorator
