"""Validadores propios del dominio.

Vive acá ``extraer_id_youtube`` y no en el templatetag porque lo necesitan dos
lugares: el filtro ``youtube_embed`` y ``validar_url_youtube``. Si el filtro no
sabe convertir una URL, el formulario tampoco deberia aceptarla.
"""

import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

TAMANIO_MAXIMO_ARCHIVO = 10 * 1024 * 1024  # 10 MB
TAMANIO_MAXIMO_GRABACION = 50 * 1024 * 1024  # 50 MB para audio/video
TAMANIO_MAXIMO_FOTO = 5 * 1024 * 1024  # 5 MB para la foto de perfil

EXTENSIONES_AUDIO = {"mp3"}
EXTENSIONES_VIDEO = {"mp4", "webm"}
EXTENSIONES_GRABACION = EXTENSIONES_AUDIO | EXTENSIONES_VIDEO

# Formatos academicos aceptados, ademas de PDF. El visor de detalle decide
# luego si puede previsualizar el contenido o si solo muestra un icono.
EXTENSIONES_PERMITIDAS = [
    "pdf",
    "txt",
    "csv",
    "pptx",
    "docx",
    "xlsx",
    "png",
    "jpg",
    "jpeg",
    "mp3",
    "mp4",
    "webm",
]

PATRON_ID_VIDEO = re.compile(r"[A-Za-z0-9_-]{11}")

_HOSTS_YOUTUBE = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
}


def extraer_id_youtube(url):
    """Devuelve el ID de un video de YouTube o None si el enlace no es valido."""
    if not url:
        return None

    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    video_id = None

    if host in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}:
        if parsed.path == "/watch":
            video_id = parse_qs(parsed.query).get("v", [None])[0]
        elif parsed.path.startswith(("/embed/", "/shorts/", "/live/")):
            video_id = parsed.path.strip("/").split("/", 1)[-1]
    elif host in {"youtu.be", "www.youtu.be"}:
        video_id = parsed.path.strip("/").split("/")[0]

    if video_id and PATRON_ID_VIDEO.fullmatch(video_id):
        return video_id
    return None


def es_url_youtube(url):
    """True si la URL apunta a un video de YouTube reproducible."""
    return extraer_id_youtube(url) is not None


def validar_url_youtube(url):
    """Acepta solo URLs de YouTube de las que se pueda extraer un video.

    Vive en el modelo y no en el form a proposito: asi el admin de Django
    tampoco puede guardar una URL que la vista no sabria embeber.
    Los valores vacios no llegan aca (Field.run_validators los descarta).
    """
    if es_url_youtube(url):
        return
    raise ValidationError(
        _(
            "Ingresa un enlace de YouTube válido (youtube.com/watch?v=... o "
            "youtu.be/...). No se aceptan links de otros sitios."
        ),
        code="url_youtube_invalida",
    )


def validar_tamanio_archivo(archivo):
    """Impide que un usuario llene el disco con un archivo enorme.

    Las grabaciones (mp3/mp4/webm) admiten hasta 50 MB; el resto de los
    formatos academicos se queda en 10 MB.
    """
    extension = Path(archivo.name or "").suffix.lower().lstrip(".")
    if extension in EXTENSIONES_GRABACION:
        limite = TAMANIO_MAXIMO_GRABACION
    else:
        limite = TAMANIO_MAXIMO_ARCHIVO
    if archivo.size > limite:
        limite_mb = limite // (1024 * 1024)
        raise ValidationError(
            _("El archivo supera el limite de %(limite)d MB."),
            code="archivo_muy_grande",
            params={"limite": limite_mb},
        )


def validar_tamanio_foto(archivo):
    """Limita la foto de perfil a 5 MB.

    El campo es un ImageField, pero Pillow no impone un tope de peso: una foto
    de camara sin comprimir puede llenar el disco sin que nadie lo note.
    """
    if archivo.size > TAMANIO_MAXIMO_FOTO:
        raise ValidationError(
            _("La foto de perfil supera el limite de 5 MB."),
            code="foto_muy_grande",
        )


# Alias historicos: la migracion 0004 referencia estos nombres al importar el
# modulo. No borrar aunque el codigo nuevo use los nombres "archivo".
validar_tamanio_pdf = validar_tamanio_archivo
TAMANIO_MAXIMO_PDF = TAMANIO_MAXIMO_ARCHIVO