"""Filtros y tags de plantilla propios de la app."""

import re
from urllib.parse import parse_qs, urlparse

from django import template

register = template.Library()

_PATRON_VIDEO = re.compile(r"[A-Za-z0-9_-]{11}")


def extraer_id_youtube(url):
    """Devuelve el ID de un video de YouTube o None si el enlace no es valido."""
    if not url:
        return None

    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    video_id = None

    if host in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        if parsed.path == "/watch":
            video_id = parse_qs(parsed.query).get("v", [None])[0]
        elif parsed.path.startswith("/embed/"):
            video_id = parsed.path.removeprefix("/embed/")
    elif host in {"youtu.be", "www.youtu.be"}:
        video_id = parsed.path.strip("/").split("/")[0]

    if video_id and _PATRON_VIDEO.fullmatch(video_id):
        return video_id
    return None


@register.filter(name="youtube_embed")
def youtube_embed(url):
    """Convierte una URL de YouTube en una URL de embed sin cookies."""
    video_id = extraer_id_youtube(url)
    if not video_id:
        return None
    return f"https://www.youtube-nocookie.com/embed/{video_id}"