"""Cliente de metadatos de YouTube vía oEmbed, sin API key.

oEmbed devuelve solo titulo, canal, miniatura y dimensiones: NO da descripcion
ni transcripcion. Por eso el resumen del proyecto combina el TITULO del video con
la descripcion que escribio el autor del apunte (ver `core.resumenes`).

Alternativas descartadas, con el motivo:

- YouTube Data API v3: necesita API key y cuota de 4000 unidades/dia.
- `youtube-transcript-api`: hoy falla desde IPs de datacenter (HTTP 429 y
  "Sign in to confirm you're not a bot").
- Scraping de `/watch`: la pagina responde HTTP 429 desde datacenter.

Todos los fallos son blandos: si no hay red, la respuesta no es JSON o el video
es privado, se devuelve `None` y el apunte se guarda igual. Solo stdlib, para no
sumar dependencias ni una key de configuracion.
"""

import json
import urllib.error
import urllib.parse
import urllib.request

OEMBED_URL = "https://www.youtube.com/oembed"
TIMEOUT_SEGUNDOS = 6
USER_AGENT = "PlataformaAcademica/1.0 (+TP2 POO III)"


def _respuesta_json(url):
    peticion = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(peticion, timeout=TIMEOUT_SEGUNDOS) as respuesta:
        return json.loads(respuesta.read().decode("utf-8"))


def obtener_metadatos(url_video):
    """Devuelve {'titulo': str, 'canal': str, 'miniatura': str} o None.

    None significa "no se pudo saber": sin red, video inexistente, privado o
    no-Youtube. No se distingue entre esos casos a proposito, porque el
    llamador no necesita saberlo y una excepcion aqui romperia la carga.
    """
    if not url_video:
        return None

    consulta = urllib.parse.urlencode(
        {"url": url_video, "format": "json"}
    )
    try:
        datos = _respuesta_json(f"{OEMBED_URL}?{consulta}")
    except (urllib.error.URLError, OSError, ValueError, json.JSONDecodeError):
        return None

    if not isinstance(datos, dict) or not datos.get("title"):
        return None

    return {
        "titulo": str(datos.get("title", ""))[:200],
        "canal": str(datos.get("author_name", ""))[:150],
        "miniatura": str(datos.get("thumbnail_url", "")),
    }
