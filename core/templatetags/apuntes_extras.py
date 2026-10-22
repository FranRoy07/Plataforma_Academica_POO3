"""Filtros y tags de plantilla propios de la app.

El parseo de URLs vive en core.validators para que el filtro y el validador
del formulario compartan una sola implementacion.
"""

from django import template

from ..previews import (
    es_audio,
    es_video,
    extension_de,
    icono_para_extension,
    puede_previsualizarse,
)
from ..validators import extraer_id_youtube

register = template.Library()


@register.filter(name="youtube_embed")
def youtube_embed(url):
    """Convierte una URL de YouTube en una URL de embed sin cookies."""
    video_id = extraer_id_youtube(url)
    if not video_id:
        return None
    return f"https://www.youtube-nocookie.com/embed/{video_id}"


@register.filter(name="icono_archivo")
def icono_archivo(nombre):
    """Clase de Bootstrap Icons segun la extension del archivo."""
    return icono_para_extension(nombre)


@register.filter(name="extension_archivo")
def extension_archivo(nombre):
    """Extension del archivo en minusculas, sin el punto."""
    return extension_de(nombre)


@register.filter(name="puede_previsualizar")
def puede_previsualizar(nombre):
    """True si el archivo se puede mostrar embebido (PDF o imagen)."""
    return puede_previsualizarse(nombre)


@register.filter(name="es_audio")
def es_audio_filtro(nombre):
    """True para grabaciones de audio (mp3)."""
    return es_audio(nombre)


@register.filter(name="es_video")
def es_video_filtro(nombre):
    """True para grabaciones de video (mp4/webm)."""
    return es_video(nombre)