
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404
from django.views.decorators.http import require_safe


ALLOWED_MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
}


@require_safe
def serve_media(request, path):
    """
    Sirve archivos multimedia desde MEDIA_ROOT.

    Solo permite imágenes con extensiones autorizadas.
    Impide acceder a archivos fuera del directorio multimedia,
    incluso mediante enlaces simbólicos.
    """

    extension = Path(path).suffix.lower()

    content_type = ALLOWED_MEDIA_TYPES.get(extension)

    if not content_type:
        raise Http404("Archivo multimedia no disponible.")

    try:
        media_root = Path(settings.MEDIA_ROOT).resolve()

        file_path = (media_root / path).resolve(strict=True)

        # Impedir salir de MEDIA_ROOT.
        file_path.relative_to(media_root)

        if not file_path.is_file():
            raise Http404("Archivo multimedia no encontrado.")

    except (OSError, ValueError, RuntimeError):
        raise Http404("Archivo multimedia no encontrado.")

    response = FileResponse(
        file_path.open("rb"),
        content_type=content_type,
        as_attachment=False,
    )

    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "no-cache"

    return response
