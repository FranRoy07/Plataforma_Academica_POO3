"""Renderiza la primera página del PDF como imagen PNG.

Se usa pypdfium2 (bindings de PDFium) y Pillow para convertirla. La vista
prevía es lo único del archivo que ve un anónimo: el PDF completo sigue detrás
del login, así que acá se renderiza SOLO la página 1.

Todo falla blando: si el PDF está corrupto, protegido por contraseña o la
librería no está instalada, se registra el motivo y se sigue. Publicar un
apunte nunca debe depender de que la preview se pueda generar.
"""

import logging
import secrets
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile

logger = logging.getLogger(__name__)

PREVIEW_NOMBRE = "preview.png"
ANCHO_MAXIMO = 900


def _abrir_documento(ruta):
    import pypdfium2

    return pypdfium2.PdfDocument(ruta)


def _guardar_imagen(pagina, destino: Path, ancho_maximo=ANCHO_MAXIMO):
    from PIL import Image

    imagen = pagina.render(scale=2).to_pil().convert("RGB")

    if imagen.width > ancho_maximo:
        alto = round(imagen.height * ancho_maximo / imagen.width)
        imagen = imagen.resize((ancho_maximo, alto), Image.LANCZOS)

    destino.parent.mkdir(parents=True, exist_ok=True)
    imagen.save(destino, format="PNG", optimize=True)


def generar_preview(apunte, ancho_maximo=ANCHO_MAXIMO):
    """Genera y guarda la preview del apunte. Devuelve True si se generó.

    Borra el archivo de preview viejo cuando cambia el PDF, para que no queden
    imagenes huerfanas en media/. Devuelve False si no se pudo generar.
    """
    if not apunte.archivo:
        return False

    anterior = apunte.preview_pdf.name if apunte.preview_pdf else ""
    if anterior:
        borrar_preview_anterior(anterior)

    if not apunte.archivo.name.lower().endswith(".pdf"):
        logger.warning("Preview omitida: %s no es un PDF", apunte.archivo.name)
        return False

    try:
        ruta = apunte.archivo.path
        documento = _abrir_documento(ruta)
        try:
            pagina = documento[0]
            nombre = f"{secrets.token_hex(8)}_{PREVIEW_NOMBRE}"
            _guardar_imagen(
                pagina,
                Path(settings.MEDIA_ROOT) / "previews" / nombre,
                ancho_maximo=ancho_maximo,
            )
        finally:
            documento.close()
    except Exception as error:  # noqa: BLE001 - ver docstring
        logger.warning(
            "No se pudo generar la preview de %s: %s", apunte.pk, error
        )
        return False

    apunte.preview_pdf.name = f"previews/{nombre}"
    return True


def borrar_preview_anterior(nombre):
    """Borra el archivo fisico de una preview. Nunca levanta excepcion."""
    try:
        ruta = Path(settings.MEDIA_ROOT) / nombre
        if ruta.is_file():
            ruta.unlink()
    except Exception as error:  # noqa: BLE001 - ver docstring
        logger.warning("No se pudo borrar la preview %s: %s", nombre, error)


def preview_bytes(apunte):
    """Devuelve los bytes del PNG de la primera pagina, o None.

    Lo usa la vista de preview para servir la imagen sin exponer el PDF ni
    depender de que /media/ este servido por el servidor web.
    """
    if not apunte.preview_pdf:
        return None
    try:
        with apunte.preview_pdf.open("rb") as archivo:
            return archivo.read()
    except Exception as error:  # noqa: BLE001 - ver docstring
        logger.warning("No se pudo leer la preview de %s: %s", apunte.pk, error)
        return None
