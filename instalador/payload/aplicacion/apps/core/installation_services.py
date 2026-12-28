
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction

from .models import InstallationConfig


@transaction.atomic
def create_initial_admin(*, admin_data, installation_data):
    """
    Crea el primer administrador general y configura
    los parámetros globales de la instalación.

    Solo funciona cuando todavía no existe ningún usuario.
    La primera empresa se creará en una fase posterior.
    """

    User = get_user_model()

    # --------------------------------------------------
    # 1. BLOQUEAR EL REGISTRO GLOBAL DE INSTALACIÓN
    # --------------------------------------------------

    try:
        installation = (
            InstallationConfig.objects
            .select_for_update()
            .get(pk=1)
        )
    except InstallationConfig.DoesNotExist:
        raise ValidationError(
            "No existe la configuración inicial. "
            "Comprueba que las migraciones están aplicadas."
        )

    # --------------------------------------------------
    # 2. COMPROBAR QUE LA INSTALACIÓN NO ESTÁ COMPLETADA
    # --------------------------------------------------

    if installation.setup_completed:
        raise ValidationError(
            "La instalación ya está completada."
        )

    if User.objects.exists():
        raise ValidationError(
            "Ya existe algún usuario. "
            "No se puede volver a ejecutar la instalación inicial."
        )

    # --------------------------------------------------
    # 3. VALIDAR LOS DATOS RECIBIDOS
    # --------------------------------------------------

    if not isinstance(admin_data, dict):
        raise ValidationError(
            "Los datos del administrador no son válidos."
        )

    if not isinstance(installation_data, dict):
        raise ValidationError(
            "Los datos de instalación no son válidos."
        )

    admin_data = admin_data.copy()
    installation_data = installation_data.copy()

    username = str(admin_data.get("username", "")).strip()
    email = str(admin_data.get("email", "")).strip()
    first_name = str(admin_data.get("first_name", "")).strip()
    last_name = str(admin_data.get("last_name", "")).strip()

    password1 = admin_data.get("password1", "")
    password2 = admin_data.get("password2", "")

    if not username:
        raise ValidationError(
            "El nombre de usuario es obligatorio."
        )

    if not password1:
        raise ValidationError(
            "La contraseña es obligatoria."
        )

    if password1 != password2:
        raise ValidationError(
            "Las contraseñas no coinciden."
        )

    # --------------------------------------------------
    # 4. VALIDAR LOS CAMPOS DE CONFIGURACIÓN
    # --------------------------------------------------

    allowed_installation_fields = {
        "installation_name",
        "country",
        "currency",
        "language",
        "timezone",
    }

    unknown_fields = (
        set(installation_data.keys())
        - allowed_installation_fields
    )

    if unknown_fields:
        raise ValidationError(
            "Se han recibido campos de instalación no permitidos: "
            + ", ".join(sorted(unknown_fields))
        )

    installation_name = str(
        installation_data.get(
            "installation_name",
            "MiProyecto ERP",
        )
    ).strip()

    if not installation_name:
        raise ValidationError(
            "El nombre de la instalación es obligatorio."
        )

    # --------------------------------------------------
    # 5. CONSTRUIR Y VALIDAR EL USUARIO
    # --------------------------------------------------

    user = User(
        username=username,
        email=email,
        first_name=first_name,
        last_name=last_name,
        is_active=True,
        active=True,
        is_staff=True,
        is_superuser=True,
        is_general_admin=True,
    )

    user.full_clean(exclude=["password"])

    validate_password(password1, user=user)

    user.set_password(password1)
    user.save()

    # --------------------------------------------------
    # 6. GUARDAR LA CONFIGURACIÓN GLOBAL
    # --------------------------------------------------

    installation.installation_name = installation_name
    installation.country = installation_data.get(
        "country",
        "ES",
    )
    installation.currency = installation_data.get(
        "currency",
        "EUR",
    )
    installation.language = installation_data.get(
        "language",
        "es",
    )
    installation.timezone = installation_data.get(
        "timezone",
        "Europe/Madrid",
    )

    installation.created_by = user

    # Todavía no se marca como completada.
    # Falta crear la primera empresa.
    installation.setup_completed = False
    installation.setup_completed_at = None

    installation.full_clean()
    installation.save()

    return {
        "user": user,
        "installation": installation,
    }
