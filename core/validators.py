"""Validadores propios del dominio."""

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

TAMANIO_MAXIMO_PDF = 10 * 1024 * 1024  # 10 MB


def validar_tamanio_pdf(archivo):
    """Impide que un usuario llene el disco con un archivo enorme."""
    if archivo.size > TAMANIO_MAXIMO_PDF:
        limite_mb = TAMANIO_MAXIMO_PDF // (1024 * 1024)
        raise ValidationError(
            _("El archivo supera el limite de %(limite)d MB."),
            code="archivo_muy_grande",
            params={"limite": limite_mb},
        )