"""Filtros y tags de plantilla propios de la app.

El parseo de URLs vive en core.validators para que el filtro y el validador
del formulario compartan una sola implementacion.
"""

from django import template

from ..validators import extraer_id_youtube

register = template.Library()


@register.filter(name="youtube_embed")
def youtube_embed(url):
    """Convierte una URL de YouTube en una URL de embed sin cookies."""
    video_id = extraer_id_youtube(url)
    if not video_id:
        return None
    return f"https://www.youtube-nocookie.com/embed/{video_id}"