
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class InstallationConfig(TimeStampedModel):
    """
    Configuración global de una instalación de MiProyecto ERP.

    Solo puede existir un registro, identificado mediante pk=1.
    No depende de ninguna empresa.
    """

    installation_name = models.CharField(
        max_length=180,
        default="MiProyecto ERP",
        verbose_name="Nombre de la instalación",
    )

    country = models.CharField(
        max_length=2,
        default="ES",
        verbose_name="País",
    )

    currency = models.CharField(
        max_length=3,
        default="EUR",
        verbose_name="Moneda",
    )

    language = models.CharField(
        max_length=5,
        default="es",
        verbose_name="Idioma",
    )

    timezone = models.CharField(
        max_length=50,
        default="Europe/Madrid",
        verbose_name="Zona horaria",
    )

    setup_completed = models.BooleanField(
        default=False,
        verbose_name="Instalación completada",
    )

    setup_completed_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Fecha de finalización",
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="installation_configs_created",
        verbose_name="Administrador inicial",
    )

    class Meta:
        verbose_name = "Configuración de instalación"
        verbose_name_plural = "Configuración de instalación"

    def save(self, *args, **kwargs):
        self.pk = 1

        if self.setup_completed and not self.setup_completed_at:
            self.setup_completed_at = timezone.now()

        if not self.setup_completed:
            self.setup_completed_at = None

        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError(
            "No se puede eliminar la configuración de instalación."
        )

    def __str__(self):
        return self.installation_name
