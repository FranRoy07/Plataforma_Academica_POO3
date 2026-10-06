"""Extraccion gratuita de palabras clave y mini resumen, sin IA externa.

Es resumen EXTRACTIVO por frecuencia de terminos: no inventa texto, elige las
frases que el propio autor ya escribio. Se descarta la opcion de llamar a
Groq o Gemini por dos motivos: agrega una dependencia de red que puede caerse
en una demo, y `youtube-transcript-api` hoy falla desde IPs de datacenter
(HTTP 429 y "Sign in to confirm you're not a bot").

Tampoco se usa scikit-learn ni NLTK: sin un corpus de referencia, TF-IDF sobre
un solo documento degrada a frecuencia de palabras, o sea, da lo mismo que un
Counter con 100 MB menos de dependencia.

Solo stdlib y funciones puras: aca no se importa nada de Django ni se toca la
base, asi que se prueba entero con SimpleTestCase.
"""

import re
import unicodedata
from collections import Counter

# Palabras vacias del español: nunca son informativas como palabra clave.
STOPWORDS_ES = frozenset(
    """
    a al algo algun alguna algunas alguno algunos ante antes aqui asi aun aunque
    bajo bien cada casi como con contra cual cuales cuando cuanto de del desde
    donde dos durante e el ella ellas ello ellos en entre era eran eres es esa
    esas ese eso esos esta estaba estan estas este esto estos estoy fue fueron
    ha habia han hasta hay la las le les lo los mas me mi mientras mio mis misma
    mismo mucha mucho muy nada ni ninguna ninguno no nos nuestra nuestro nuestros
    nunca o os otra otras otro otros para pero poco por porque que quien quienes
    se sea segun ser si sido siempre sin sobre solo son su sus tambien tanto te
    tener tiene tienen toda todas todo todos tras tu tus un una uno unos usted
    ustedes va vamos van ver vez y ya yo
    """.split()
)

# Palabras que son ruido aunque no sean stopwords clasicas del español.
_TECNICAS_RUIDO = frozenset(
    """
    apunte apuntes clase taller guia resumen ejemplo figura tabla parte tema
    contenido informacion datos ver pagina capitulo usando segun segun esto
    """.split()
)

_RE_TOKEN = re.compile(r"[a-z0-9]+")
_RE_PALABRA = re.compile(r"[a-z0-9áéíóúñü]{4,}", re.IGNORECASE)
_RE_ORACION = re.compile(r"[^.!?\n]+[.!?]?")
_LONGITUD_MINIMA = 8


def quitar_acentos(texto):
    """'Programación' -> 'programacion' para comparar sin depender del encoding."""
    normal = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in normal if unicodedata.category(c) != "Mn")


def tokenizar(texto):
    """Parte el texto en palabras utiles, sin acentos ni palabras vacias."""
    if not texto:
        return []
    return [
        palabra
        for palabra in _RE_TOKEN.findall(quitar_acentos(texto))
        if len(palabra) >= _LONGITUD_MINIMA
        and palabra not in STOPWORDS_ES
        and palabra not in _TECNICAS_RUIDO
        and not palabra.isdigit()
    ]


def contar_palabras(texto):
    """Devuelve un Counter con las palabras ya filtradas."""
    return Counter(tokenizar(texto))


def extraer_palabras_clave(texto, limite=10):
    """Devuelve las palabras mas repetidas, de mas a menos.

    En empate gana la que aparece antes: asi "polimorfismo" le gana a
    "herencia" cuando ambos salen dos veces, que es el orden util.
    """
    if not texto:
        return []
    conteo = contar_palabras(texto)
    if not conteo:
        return []
    orden = {palabra: i for i, palabra in enumerate(tokenizar(texto))}
    top = sorted(conteo.items(), key=lambda par: (-par[1], orden.get(par[0], 0)))
    return [palabra for palabra, _ in top[:limite]]


def _dividir_oraciones(texto):
    return [m.group().strip() for m in _RE_ORACION.finditer(texto or "") if m.group().strip()]


def mini_resumen(texto, oraciones=3):
    """Elige las oraciones mas relevantes y las devuelve en su orden original.

    Puntua cada_oracion por la densidad de palabras clave, divided por la raiz
    de su largo para que un parrafo enorme no gane solo por repetir terminos.
    """
    if not texto:
        return ""
    clave = set(extraer_palabras_clave(texto, limite=15))
    candidatas = _dividir_oraciones(texto)
    if not candidatas:
        return ""
    if len(candidatas) <= oraciones:
        return " ".join(candidatas)

    puntajes = {}
    for indice, oracion in enumerate(candidatas):
        palabras = set(_RE_PALABRA.findall(quitar_acentos(oracion)))
        if not palabras:
            puntajes[indice] = 0.0
            continue
        peso = sum(1 for palabra in palabras if palabra in clave)
        puntajes[indice] = peso / (len(palabras) ** 0.5)

    mejores = sorted(
        sorted(puntajes, key=lambda i: (-puntajes[i], i))[:oraciones]
    )
    return " ".join(candidatas[i] for i in mejores)


def analizar_descripcion(texto, limite=10, oraciones=3):
    """Devuelve (palabras_clave_texto, resumen) listo para guardar en el modelo."""
    claves = extraer_palabras_clave(texto, limite=limite)
    return ", ".join(claves), mini_resumen(texto, oraciones=oraciones)


# Un titulo de YouTube suele traer el tema entre parentesis o despues de un
# separador: "POO III - herencia (parte 2)", "Explicacion de polimorfismo".
# Eso es lo que el usuario quiere ver como "titulos importantes".
_RE_TITULO_SEPARADOR = re.compile(r"\s*[-–—|:]\s*")
_RE_PARENTESIS = re.compile(r"\(([^)]{3,80})\)")
# Pedazos que no nombran un tema, solo marcan la parte del video. Se filtran
# solo si el trozo es ENTERAMENTE uno de estos: "parte 2 de herencia" tiene que
# sobrevivir, porque "herencia" es justamente el tema.
_PARTICULAS_TITULO = frozenset(
    """
    parte capitulo tema clase parcial taller epoca final intro introduccion
    ejemplo resumen explicacion video nueva parte
    """.split()
)


def _nombra_un_tema(texto):
    """True si el trozo tiene al menos una palabra que no sea una particula.

    "parte 2" y "Tema 4" son ruido: marcan la parte del video pero no dicen de
    que es. "parte 2 de herencia" NO es ruido, porque "herencia" si nombra algo.
    Se usa _RE_PALABRA y no tokenizar() porque acá interesa la palabra cruda,
    aunque sea corta o stopword ("Programacion con Objetos").
    """
    palabras = _RE_PALABRA.findall(quitar_acentos(texto))
    return any(palabra not in _PARTICULAS_TITULO for palabra in palabras)


def titulos_importantes(texto, limite=5):
    """Saca del titulo del video los fragmentos que nombran el tema.

    Devuelve una lista de strings, sin vacios ni duplicados, en el orden en que
    aparecen. Si no hay ningun separador util, devuelve el titulo entero: es
    mejor mostrar "Herencia en POO" que no mostrar nada.
    """
    if not texto or not texto.strip():
        return []

    base = texto.strip()
    candidatos = []

    for parentesis in _RE_PARENTESIS.findall(base):
        limpio = parentesis.strip()
        if len(limpio) >= 3 and _nombra_un_tema(limpio):
            candidatos.append(limpio)

    for trozo in _RE_TITULO_SEPARADOR.split(base):
        limpio = trozo.strip(" -–—|:")
        if limpio and _nombra_un_tema(limpio):
            candidatos.append(limpio)

    vistos = set()
    unicos = []
    for candidato in candidatos:
        clave = quitar_acentos(candidato.lower())
        if clave and clave not in vistos:
            vistos.add(clave)
            unicos.append(candidato)

    # "Herencia en POO" no tiene separador ni parentesis: el titulo entero es el
    # unico tema, asi que se muestra tal cual.
    if not unicos and _nombra_un_tema(base):
        unicos.append(base)
    return unicos[:limite]


def analizar_video(titulo_video, descripcion, limite_claves=10, oraciones=3):
    """Analiza el video: el TITULO del video manda, la descripcion completa.

    Devuelve un dict con palabras_clave, resumen y titulos_importantes. oEmbed
    no entrega transcripcion, asi que el resumen se apoya en el titulo y en lo
    que escribio el autor; sin video o sin descripcion cae a la descripcion sola.
    """
    partes = [p for p in (titulo_video or "", descripcion or "") if p.strip()]
    texto = " ".join(partes)

    claves, resumen = analizar_descripcion(
        texto, limite=limite_claves, oraciones=oraciones
    )
    return {
        "palabras_clave": claves,
        "resumen": resumen,
        "titulos_importantes": titulos_importantes(titulo_video),
    }