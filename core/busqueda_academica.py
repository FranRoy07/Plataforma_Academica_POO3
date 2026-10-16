"""Búsqueda bibliográfica externa (OpenAlex, CORE y OpenLibrary).

Mismo patrón blando que `core/youtube.py`: solo stdlib (`urllib`), timeout corto
y, si algo falla, se devuelve una lista vacía en vez de romper la vista.

Fuentes:
- OpenAlex (`api.openalex.org/works`): abierta, sin key. Aporta la primera lista.
- CORE (`api.core.ac.uk/v3/search/works`): exige API key. Si no hay key
  configurada, la segunda búsqueda cae a OpenAlex con `has_fulltext:true` y se
  deja un `logger.warning` para acordarse de pedirla.
- OpenLibrary (`openlibrary.org/search.json`): abierta, sin key. Aporta libros
  y su enlace a Internet Archive cuando el escaneo es de lectura pública.
"""

import json
import logging
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings

logger = logging.getLogger(__name__)

OPENALEX_WORKS = "https://api.openalex.org/works"
CORE_SEARCH = "https://api.core.ac.uk/v3/search/works"
OPENLIBRARY_SEARCH = "https://openlibrary.org/search.json"
TIMEOUT_SEGUNDOS = 4
USER_AGENT = "PlataformaAcademica/1.0 (+TP2 POO III)"
MAX_RESULTADOS = 5

_advertido_sin_key = False


def _pedir(url, cabeceras=None):
    """GET a una API externa y JSON parseado, o None si algo falla."""
    cabeceras_finales = {"User-Agent": USER_AGENT}
    if cabeceras:
        cabeceras_finales.update(cabeceras)
    peticion = urllib.request.Request(url, headers=cabeceras_finales)
    try:
        with urllib.request.urlopen(peticion, timeout=TIMEOUT_SEGUNDOS) as respuesta:
            return json.loads(respuesta.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError, json.JSONDecodeError):
        return None


def _texto(valor, limite=300):
    return str(valor or "").strip()[:limite]


def _autores_openalex(obra):
    nombres = []
    for autoria in obra.get("authorships") or []:
        autor = autoria.get("author") or {}
        nombre = _texto(autor.get("display_name"), 120)
        if nombre:
            nombres.append(nombre)
    if not nombres:
        return ""
    if len(nombres) > 3:
        return ", ".join(nombres[:3]) + " et al."
    return ", ".join(nombres)


def _normalizar_openalex(obra, fuente):
    titulo = _texto(obra.get("title"), 300)
    if not titulo:
        return None

    doi = _texto(obra.get("doi"), 200)
    if doi and not doi.startswith("http"):
        doi = f"https://doi.org/{doi}"

    primary = obra.get("primary_location") or {}
    best_oa = obra.get("best_oa_location") or {}
    acceso = obra.get("open_access") or {}

    return {
        "titulo": titulo,
        "autores": _autores_openalex(obra),
        "anio": obra.get("publication_year"),
        "doi_url": doi or _texto(primary.get("landing_page_url"), 500),
        "pdf_url": _texto(best_oa.get("pdf_url"), 500)
        or _texto(acceso.get("oa_url"), 500),
        "fuente": fuente,
    }


def _buscar_openalex(termino, fuente, filtro=""):
    consulta = urllib.parse.urlencode({"search": termino, "per-page": MAX_RESULTADOS})
    url = f"{OPENALEX_WORKS}?{consulta}"
    if filtro:
        url = f"{url}&{filtro}"

    datos = _pedir(url)
    if not datos:
        return []

    resultados = []
    for obra in datos.get("results") or []:
        normalizada = _normalizar_openalex(obra, fuente)
        if normalizada:
            resultados.append(normalizada)
    return resultados


def _buscar_core(termino, key):
    consulta = urllib.parse.urlencode({"q": termino, "limit": MAX_RESULTADOS})
    datos = _pedir(
        f"{CORE_SEARCH}?{consulta}",
        cabeceras={"Authorization": f"Bearer {key}"},
    )
    if not datos:
        return []

    resultados = []
    for obra in datos.get("results") or []:
        titulo = _texto(obra.get("title"), 300)
        if not titulo:
            continue

        autores = obra.get("authors")
        if isinstance(autores, list):
            nombres = [
                _texto(a.get("name") if isinstance(a, dict) else a, 120)
                for a in autores
            ]
            autores_txt = ", ".join(n for n in nombres if n)
        else:
            autores_txt = _texto(autores, 300)

        resultados.append(
            {
                "titulo": titulo,
                "autores": autores_txt,
                "anio": obra.get("yearPublished"),
                "doi_url": _texto(obra.get("doi"), 500),
                "pdf_url": _texto(obra.get("downloadUrl"), 500),
                "fuente": "CORE",
            }
        )
    return resultados


def _autores_lista(autores):
    """Une una lista de nombres (o un string) en un texto legible."""
    if isinstance(autores, list):
        nombres = [_texto(a, 120) for a in autores]
        nombres = [n for n in nombres if n]
    else:
        nombres = [n for n in [_texto(autores, 300)] if n]
    if not nombres:
        return ""
    if len(nombres) > 3:
        return ", ".join(nombres[:3]) + " et al."
    return ", ".join(nombres)


def _normalizar_openlibrary(doc):
    titulo = _texto(doc.get("title"), 300)
    if not titulo:
        return None

    clave = _texto(doc.get("key"), 200)
    if clave.startswith("/"):
        url = f"https://openlibrary.org{clave}"
    else:
        url = _texto(doc.get("url"), 500)

    # Solo se ofrece descarga cuando el escaneo es de lectura publica en
    # Internet Archive; los libros "prestables" no dan un PDF directo.
    pdf_url = ""
    if doc.get("public_scan_b"):
        identificadores = doc.get("ia") or []
        if isinstance(identificadores, list) and identificadores:
            pdf_url = f"https://archive.org/details/{_texto(identificadores[0], 120)}"

    return {
        "titulo": titulo,
        "autores": _autores_lista(doc.get("author_name")),
        "anio": doc.get("first_publish_year"),
        "doi_url": url,
        "pdf_url": pdf_url,
        "fuente": "OpenLibrary",
    }


def _buscar_openlibrary(termino):
    consulta = urllib.parse.urlencode({"q": termino, "limit": MAX_RESULTADOS})
    datos = _pedir(f"{OPENLIBRARY_SEARCH}?{consulta}")
    if not datos:
        return []

    resultados = []
    for doc in datos.get("docs") or []:
        normalizada = _normalizar_openlibrary(doc)
        if normalizada:
            resultados.append(normalizada)
    return resultados


def _segunda_fuente(termino):
    key = getattr(settings, "CORE_API_KEY", "")
    if key:
        return _buscar_core(termino, key)

    _avisar_sin_key()
    return _buscar_openalex(
        termino, fuente="OpenAlex (texto completo)", filtro="filter=has_fulltext:true"
    )


def _avisar_sin_key():
    global _advertido_sin_key
    if _advertido_sin_key:
        return
    _advertido_sin_key = True
    logger.warning(
        "CORE_API_KEY no configurada: la segunda fuente usa OpenAlex con "
        "texto completo. Pedí una key en https://core.ac.uk/services/api y "
        "exportá CORE_API_KEY para activar CORE."
    )


def buscar(termino):
    """Combina OpenAlex + CORE + OpenLibrary y devuelve una lista normalizada."""
    termino = _texto(termino, 200)
    if not termino:
        return []

    resultados = _buscar_openalex(termino, fuente="OpenAlex")
    resultados += _segunda_fuente(termino)
    resultados += _buscar_openlibrary(termino)
    return resultados[: MAX_RESULTADOS * 3]
