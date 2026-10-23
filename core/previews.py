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

from .validators import EXTENSIONES_AUDIO, EXTENSIONES_VIDEO

logger = logging.getLogger(__name__)

PREVIEW_NOMBRE = "preview.png"
ANCHO_MAXIMO = 900
EXTENSIONES_IMAGEN = {"png", "jpg", "jpeg"}


def extension_de(nombre):
    """Extension en minusculas sin el punto, o cadena vacia."""
    if not nombre:
        return ""
    return Path(nombre).suffix.lower().lstrip(".")


def es_imagen(nombre):
    return extension_de(nombre) in EXTENSIONES_IMAGEN


def es_pdf(nombre):
    return extension_de(nombre) == "pdf"


def es_audio(nombre):
    return extension_de(nombre) in EXTENSIONES_AUDIO


def es_video(nombre):
    return extension_de(nombre) in EXTENSIONES_VIDEO


def puede_previsualizarse(nombre):
    """True si el navegador puede mostrar el archivo embebido en el visor.

    Audio y video no entran aca: el visor de PDF/imagenes los renderizaria como
    <img>. El detalle los reproduce con <audio>/<video> en una rama propia.
    """
    return es_pdf(nombre) or es_imagen(nombre)


def icono_para_extension(nombre):
    """Clase de Bootstrap Icons sugerida para un archivo segun su extension."""
    return {
        "pdf": "bi-file-earmark-pdf",
        "txt": "bi-file-earmark-text",
        "csv": "bi-file-earmark-spreadsheet",
        "xlsx": "bi-file-earmark-excel",
        "docx": "bi-file-earmark-word",
        "pptx": "bi-file-earmark-slides",
        "png": "bi-file-earmark-image",
        "jpg": "bi-file-earmark-image",
        "jpeg": "bi-file-earmark-image",
        "mp3": "bi-file-earmark-music",
        "mp4": "bi-file-earmark-play",
        "webm": "bi-file-earmark-play",
    }.get(extension_de(nombre), "bi-file-earmark")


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


def _guardar_archivo_imagen(ruta_origen, destino: Path, ancho_maximo=ANCHO_MAXIMO):
    from PIL import Image

    with Image.open(ruta_origen) as original:
        imagen = original.convert("RGB")
        if imagen.width > ancho_maximo:
            alto = round(imagen.height * ancho_maximo / imagen.width)
            imagen = imagen.resize((ancho_maximo, alto), Image.LANCZOS)
        destino.parent.mkdir(parents=True, exist_ok=True)
        imagen.save(destino, format="PNG", optimize=True)


def generar_preview(apunte, ancho_maximo=ANCHO_MAXIMO):
    """Genera y guarda la preview del apunte. Devuelve True si se generó.

    Soporta PDF (pagina 1) e imagenes. El resto de los formatos (txt, docx,
    pptx, xlsx, csv) no tiene miniatura: se muestra un icono en su lugar.
    Borra el archivo de preview viejo cuando cambia el archivo, para que no
    queden imagenes huerfanas en media/. Devuelve False si no se pudo generar.
    """
    if not apunte.archivo:
        return False

    anterior = apunte.preview_pdf.name if apunte.preview_pdf else ""
    nombre_archivo = apunte.archivo.name

    if not puede_previsualizarse(nombre_archivo):
        # El archivo nuevo no tiene miniatura: la preview vieja ya no representa
        # el contenido. Se borra y se limpia el campo para que el template no
        # siga mostrando la pagina del PDF anterior.
        if anterior:
            borrar_preview_anterior(anterior)
        apunte.preview_pdf = None
        logger.warning("Preview omitida: %s no admite miniatura", nombre_archivo)
        return False

    destino = None
    try:
        ruta = apunte.archivo.path
        nombre = f"{secrets.token_hex(8)}_{PREVIEW_NOMBRE}"
        destino = Path(settings.MEDIA_ROOT) / "previews" / nombre
        if es_pdf(nombre_archivo):
            documento = _abrir_documento(ruta)
            try:
                pagina = documento[0]
                _guardar_imagen(pagina, destino, ancho_maximo=ancho_maximo)
            finally:
                documento.close()
        else:
            _guardar_archivo_imagen(ruta, destino, ancho_maximo=ancho_maximo)
    except Exception as error:  # noqa: BLE001 - ver docstring
        # No se toca la preview anterior: si el PDF nuevo esta corrupto, la
        # imagen que ya funcionaba sigue siendo mejor que ninguna.
        if destino is not None:
            try:
                destino.unlink(missing_ok=True)
            except OSError:
                pass
        logger.warning(
            "No se pudo generar la preview de %s: %s", apunte.pk, error
        )
        return False

    apunte.preview_pdf.name = f"previews/{nombre}"
    if anterior and anterior != apunte.preview_pdf.name:
        borrar_preview_anterior(anterior)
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
