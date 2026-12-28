
from copy import deepcopy

from django.core.exceptions import ValidationError
from django.db import transaction

from .models import DocumentTemplate


DEFAULT_TEMPLATE_NAME = "Corporativa azul"


DEFAULT_TEMPLATE_CONFIGURATION = {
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


TEMPLATE_PRESETS = [
    {
        "name": "Corporativa azul",
        "description": (
            "Diseño corporativo azul, profesional y equilibrado. "
            "Plantilla general predeterminada de la empresa."
        ),
        "is_default": True,
        "configuration": DEFAULT_TEMPLATE_CONFIGURATION,
    },
    {
        "name": "Moderna verde",
        "description": (
            "Diseño moderno con tonos verdes, cabecera limpia "
            "y tablas de presentación actual."
        ),
        "is_default": False,
        "configuration": {
            **deepcopy(DEFAULT_TEMPLATE_CONFIGURATION),
            "colors": {
                "primary": "#28745B",
                "secondary": "#EFF7F2",
                "text": "#252525",
                "muted": "#66736B",
                "border": "#B8CEC1",
                "table_header": "#28745B",
                "table_header_text": "#FFFFFF",
            },
        },
    },
    {
        "name": "Elegante oscura",
        "description": (
            "Diseño elegante con tonos antracita y detalles "
            "discretos. Optimizado para mantener buena legibilidad."
        ),
        "is_default": False,
        "configuration": {
            **deepcopy(DEFAULT_TEMPLATE_CONFIGURATION),
            "colors": {
                "primary": "#343A40",
                "secondary": "#F2F2F2",
                "text": "#252525",
                "muted": "#666666",
                "border": "#A8A8A8",
                "table_header": "#343A40",
                "table_header_text": "#FFFFFF",
            },
        },
    },
    {
        "name": "Minimalista",
        "description": (
            "Diseño sencillo en blanco y negro, con líneas "
            "finas y presentación limpia."
        ),
        "is_default": False,
        "configuration": {
            **deepcopy(DEFAULT_TEMPLATE_CONFIGURATION),
            "colors": {
                "primary": "#333333",
                "secondary": "#FAFAFA",
                "text": "#222222",
                "muted": "#777777",
                "border": "#D5D5D5",
                "table_header": "#EEEEEE",
                "table_header_text": "#222222",
            },
        },
    },
]


def _validate_company(company):
    if company is None or not getattr(company, "pk", None):
        raise ValidationError(
            "Debes indicar una empresa guardada."
        )


def _lock_company(company):
    _validate_company(company)

    return company.__class__.objects.select_for_update().get(
        pk=company.pk
    )


def _validate_document_type(document_type):
    valid_types = {
        value
        for value, label in DocumentTemplate.TYPES
    }

    if document_type not in valid_types:
        raise ValidationError(
            "El tipo de documento seleccionado no es válido."
        )


def _validate_name(name):
    name = (name or "").strip()

    if not name:
        raise ValidationError(
            "El nombre de la plantilla es obligatorio."
        )

    if len(name) > 120:
        raise ValidationError(
            "El nombre no puede superar los 120 caracteres."
        )

    return name


def _validate_configuration(configuration):
    if configuration is None:
        return {}

    if not isinstance(configuration, dict):
        raise ValidationError(
            "La configuración debe ser un objeto válido."
        )

    return deepcopy(configuration)


def _get_locked_template(company, template_id):
    _lock_company(company)

    try:
        return DocumentTemplate.objects.select_for_update().get(
            pk=template_id,
            company=company,
        )
    except DocumentTemplate.DoesNotExist:
        raise ValidationError(
            "La plantilla no existe en la empresa activa."
        )


def _templates_for_type(company, document_type):
    return DocumentTemplate.objects.filter(
        company=company,
        document_type=document_type,
    )


def _ensure_default(company, document_type):
    """
    Garantiza que exista una plantilla predeterminada activa
    para el tipo de documento indicado.
    """

    templates = _templates_for_type(
        company,
        document_type,
    )

    default_template = templates.filter(
        is_default=True,
        active=True,
    ).order_by("id").first()

    if default_template is None:
        default_template = templates.filter(
            active=True,
        ).order_by("id").first()

        if default_template is None:
            return None

        default_template.is_default = True
        default_template.save(
            update_fields=["is_default", "updated_at"]
        )

    templates.exclude(
        pk=default_template.pk
    ).filter(
        is_default=True
    ).update(
        is_default=False
    )

    return default_template


@transaction.atomic
def initialize_company_document_templates(company):
    """
    Crea las cuatro plantillas generales iniciales de una empresa.

    Es idempotente: no duplica plantillas existentes ni
    sobrescribe configuraciones personalizadas.
    """

    company = _lock_company(company)

    templates = DocumentTemplate.objects.filter(
        company=company,
        document_type="",
    )

    for preset in TEMPLATE_PRESETS:
        template = templates.filter(
            name=preset["name"]
        ).first()

        if template is None:
            DocumentTemplate.objects.create(
                company=company,
                name=preset["name"],
                description=preset["description"],
                document_type="",
                is_default=False,
                configuration=deepcopy(
                    preset["configuration"]
                ),
                footer_text="",
                active=True,
            )

    default_template = _ensure_default(
        company,
        "",
    )

    if default_template is None:
        raise ValidationError(
            "No existe ninguna plantilla general activa "
            "para establecer como predeterminada."
        )

    return default_template


@transaction.atomic
def create_document_template(
    company,
    *,
    name,
    description="",
    document_type="",
    configuration=None,
    footer_text="",
    active=True,
    is_default=False,
):
    """
    Crea una plantilla para la empresa indicada.

    Si se solicita como predeterminada, sustituye la anterior.
    Si todavía no existe una predeterminada activa, la nueva
    plantilla activa se establece automáticamente.
    """

    company = _lock_company(company)

    name = _validate_name(name)
    _validate_document_type(document_type)

    configuration = _validate_configuration(
        configuration
    )

    if _templates_for_type(
        company,
        document_type,
    ).filter(name=name).exists():
        raise ValidationError(
            "Ya existe una plantilla con ese nombre "
            "para este tipo de documento."
        )

    if is_default and not active:
        raise ValidationError(
            "Una plantilla inactiva no puede ser predeterminada."
        )

    template = DocumentTemplate.objects.create(
        company=company,
        name=name,
        description=(description or "").strip(),
        document_type=document_type,
        configuration=configuration,
        footer_text=footer_text or "",
        active=active,
        is_default=False,
    )

    current_default = _templates_for_type(
        company,
        document_type,
    ).filter(
        is_default=True,
        active=True,
    ).exclude(
        pk=template.pk
    ).first()

    if active and (is_default or current_default is None):
        _templates_for_type(
            company,
            document_type,
        ).exclude(
            pk=template.pk
        ).update(
            is_default=False
        )

        template.is_default = True
        template.save(
            update_fields=["is_default", "updated_at"]
        )

    return template


@transaction.atomic
def update_document_template(
    company,
    template_id,
    *,
    name,
    description="",
    document_type="",
    configuration=None,
    footer_text="",
):
    """
    Actualiza los datos y la configuración de una plantilla.

    Si cambia el tipo de documento y era predeterminada,
    se conserva como predeterminada en el nuevo tipo y se
    garantiza otra predeterminada en el tipo anterior.
    """

    template = _get_locked_template(
        company,
        template_id,
    )

    name = _validate_name(name)
    _validate_document_type(document_type)

    configuration = _validate_configuration(
        configuration
    )

    if _templates_for_type(
        company,
        document_type,
    ).exclude(
        pk=template.pk
    ).filter(
        name=name
    ).exists():
        raise ValidationError(
            "Ya existe una plantilla con ese nombre "
            "para este tipo de documento."
        )

    old_document_type = template.document_type
    was_default = template.is_default

    template.name = name
    template.description = (description or "").strip()
    template.document_type = document_type
    template.configuration = configuration
    template.footer_text = footer_text or ""

    template.save(
        update_fields=[
            "name",
            "description",
            "document_type",
            "configuration",
            "footer_text",
            "updated_at",
        ]
    )

    if was_default and old_document_type != document_type:
        _templates_for_type(
            company,
            old_document_type,
        ).exclude(
            pk=template.pk
        ).update(
            is_default=False
        )

        _ensure_default(
            company,
            old_document_type,
        )

        _templates_for_type(
            company,
            document_type,
        ).exclude(
            pk=template.pk
        ).update(
            is_default=False
        )

        template.is_default = True
        template.save(
            update_fields=["is_default", "updated_at"]
        )

    return template


@transaction.atomic
def duplicate_document_template(
    company,
    template_id,
    *,
    name=None,
):
    """
    Duplica una plantilla conservando su configuración.

    La copia nunca será predeterminada automáticamente,
    salvo que sea la única plantilla activa de su tipo.
    """

    original = _get_locked_template(
        company,
        template_id,
    )

    if name is None:
        base_name = f"{original.name} (copia)"
        name = base_name
        counter = 2

        while _templates_for_type(
            company,
            original.document_type,
        ).filter(name=name).exists():
            name = f"{base_name} {counter}"
            counter += 1

    return create_document_template(
        company,
        name=name,
        description=original.description,
        document_type=original.document_type,
        configuration=deepcopy(original.configuration),
        footer_text=original.footer_text,
        active=True,
        is_default=False,
    )


@transaction.atomic
def set_default_document_template(
    company,
    template_id,
):
    """
    Establece una plantilla activa como predeterminada
    para su tipo de documento.
    """

    template = _get_locked_template(
        company,
        template_id,
    )

    if not template.active:
        raise ValidationError(
            "No puedes establecer como predeterminada "
            "una plantilla inactiva."
        )

    _templates_for_type(
        company,
        template.document_type,
    ).update(
        is_default=False
    )

    template.is_default = True
    template.save(
        update_fields=["is_default", "updated_at"]
    )

    return template


@transaction.atomic
def set_document_template_active(
    company,
    template_id,
    active,
):
    """
    Activa o desactiva una plantilla.

    Si se desactiva la predeterminada, se selecciona otra
    plantilla activa del mismo tipo cuando exista.
    No permite dejar el tipo sin plantilla activa.
    """

    template = _get_locked_template(
        company,
        template_id,
    )

    active = bool(active)

    if template.active == active:
        return template

    if not active:
        alternatives = _templates_for_type(
            company,
            template.document_type,
        ).filter(
            active=True,
        ).exclude(
            pk=template.pk
        ).order_by("id")

        if not alternatives.exists():
            raise ValidationError(
                "No puedes desactivar la única plantilla activa "
                "de este tipo."
            )

        if template.is_default:
            replacement = alternatives.first()

            _templates_for_type(
                company,
                template.document_type,
            ).update(
                is_default=False
            )

            replacement.is_default = True
            replacement.save(
                update_fields=["is_default", "updated_at"]
            )

        template.is_default = False

    template.active = active
    template.save(
        update_fields=[
            "active",
            "is_default",
            "updated_at",
        ]
    )

    return template


@transaction.atomic
def delete_document_template(
    company,
    template_id,
):
    """
    Elimina una plantilla.

    Si era predeterminada, asigna otra plantilla activa
    del mismo tipo antes de eliminarla.

    No permite eliminar la única plantilla activa
    de un tipo de documento.
    """

    template = _get_locked_template(
        company,
        template_id,
    )

    alternatives = _templates_for_type(
        company,
        template.document_type,
    ).filter(
        active=True,
    ).exclude(
        pk=template.pk
    ).order_by("id")

    if template.active and not alternatives.exists():
        raise ValidationError(
            "No puedes eliminar la única plantilla activa "
            "de este tipo."
        )

    if template.is_default:
        replacement = alternatives.first()

        if replacement is None:
            raise ValidationError(
                "No se puede eliminar la plantilla "
                "predeterminada sin una alternativa activa."
            )

        _templates_for_type(
            company,
            template.document_type,
        ).update(
            is_default=False
        )

        replacement.is_default = True
        replacement.save(
            update_fields=["is_default", "updated_at"]
        )

    template.delete()
