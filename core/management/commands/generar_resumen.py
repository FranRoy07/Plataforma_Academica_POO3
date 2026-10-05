"""Genera resumen_funcionalidades.pdf: estado actual y mejoras proximas.

Usa Pillow (ya dependencia) con las fuentes de Segoe UI de Windows. El
documento se construye con una lista de tuplas (estilo, texto) para que
actualizar el resumen sea editar la constante CONTENIDO y volver a correrlo.
"""

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from PIL import Image, ImageDraw, ImageFont

FUENTES = Path(r"C:\Windows\Fonts")
ANCHO, ALTO = 1240, 1754
DPI = 150
MARGEN = 96
ANCHO_UTIL = ANCHO - MARGEN * 2

TINTA = (31, 33, 48)
APAGADO = (91, 100, 116)
MARCA = (79, 70, 229)
LINEA = (216, 219, 228)
FONDO = (255, 255, 255)

# (estilo, texto). Estilos: h1, h2, p, li, gap, bullet, regla.
CONTENIDO = [
    ("h1", "Apuntes U"),
    ("sub", "Resumen de funcionalidades y mejoras proximas"),
    ("sub", "TP2 - Programacion Orientada a Objetos III  |  Django 5.2  |  SQLite"),

    ("regla", ""),
    ("h2", "1. Que es la aplicacion"),
    ("p", "Plataforma academica para compartir apuntes en PDF con la comunidad "
          "universitaria. El listado y el detalle son publicos para que cualquiera "
          "pueda explorar el material, pero el archivo completo y el video solo se "
          "entregan a quien tiene sesion iniciada."),
    ("p", "El proyecto esta disenado para instalarse en el celular como PWA, sin "
          "build de frontend ni publicacion en tiendas."),

    ("h2", "2. Stack y arquitectura"),
    ("li", "Python 3.12 y Django 5.2 con una unica app: core."),
    ("li", "Bootstrap 5.3 y Bootstrap Icons por CDN. CSS y JS propios en static/."),
    ("li", "Vistas genericas de Django, no funciones sueltas."),
    ("li", "SQLite como base de datos, con 4 migraciones aplicadas."),
    ("li", "CI en GitHub Actions ejecutando check y test."),
    ("li", "Codigo, vistas, campos y textos en espanol."),

    ("h2", "3. Funcionalidades implementadas"),

    ("h2", "3.1 Cuentas y acceso"),
    ("li", "Alta de usuario con nombre, apellido, email, carrera y usuario unico."),
    ("li", "El registro abre sesion en el mismo paso, sin pasar por el login."),
    ("li", "Login con respetode la pagina de destino (parametro next)."),
    ("li", "Logout por POST con token CSRF."),
    ("li", "Validacion de contrasena con los validadores de Django."),
    ("li", "Mensajes de confirmacion con django.contrib.messages."),

    ("h2", "3.2 Publicacion de apuntes"),
    ("li", "Solo usuarios con sesion pueden publicar (LoginRequiredMixin)."),
    ("li", "El autor se asigna en la vista, nunca desde el template."),
    ("li", "Titulo, descripcion, materia obligatoria, profesor opcional y video de YouTube."),
    ("li", "El archivo acepta unicamente PDF y hasta 10 MB."),
    ("li", "Mensaje de exito y redireccion al detalle del apunte nuevo."),

    ("h2", "3.3 Listado y busqueda"),
    ("li", "Listado paginado de a 12 apuntes por pagina."),
    ("li", "Busqueda por titulo o por materia, desde la barra de navegacion."),
    ("li", "Estado vacio cuando la busqueda no arroja resultados."),

    ("h2", "3.4 Detalle y control de acceso"),
    ("li", "Publico: titulo, materia, codigo, profesor, autor, fecha y un extracto."),
    ("li", "Con sesion: descripcion completa, video embebido y descarga del PDF."),
    ("li", "Sin sesion: tarjeta de acceso con botones para entrar o crear cuenta."),
    ("li", "El HTML anonimo no incluye la URL del archivo ni el video."),

    ("h2", "3.5 Perfil"),
    ("li", "Vista de perfil restringida a usuarios con sesion."),

    ("h2", "3.6 Instalable en el celular (PWA)"),
    ("li", "Manifiesto con iconos generados por codigo."),
    ("li", "Service worker con estrategia network-first para navegaciones."),
    ("li", "Pagina de respaldo offline."),
    ("li", "Boton Instalar app que aparece solo si el navegador lo permite."),
    ("li", "Trazado correcto de las areas seguras del dispositivo."),

    ("h2", "3.7 Diseño y accesibilidad"),
    ("li", "Tema claro y oscuro con selector persistente."),
    ("li", "Barra de navegacion con silueta unica y jerarquia clara."),
    ("li", "Ayuda y errores de formulario enlazados por ARIA."),
    ("li", "Enlace para saltar al contenido y foco visible por teclado."),

    ("h2", "4. Verificacion"),
    ("p", "El proyecto se valida antes de darset por terminado:"),
    ("li", "33 tests automaticos, todos en verde."),
    ("li", "manage.py check sin observaciones."),
    ("li", "makemigrations --check confirma que no faltan migraciones."),
    ("li", "Tests que cubren el acceso anonimo frente al autenticado."),

    ("regla", ""),
    ("h2", "5. Mejoras proximas"),

    ("h2", "5.1 Dominio ya modelado pero sin interfaz"),
    ("li", "Calificacion y comentario por apunte (puntaje de 1 a 5): el modelo, "
           "el admin y la migracion existen, pero ninguna vista lo usa."),
    ("li", "Profesores: se cargan solo por admin o con datos iniciales; falta "
           "pantalla para crearlos y editarlos."),

    ("h2", "5.2 Edicion y borrado"),
    ("li", "No hay vistas para editar ni para borrar apuntes."),
    ("li", "El perfil no se puede editar."),

    ("h2", "5.3 Puesta en produccion"),
    ("li", "Servir media y estaticos desde el servidor web o agregar WhiteNoise."),
    ("li", "Definir las variables de entorno de secreto, dominios y CSRF."),
    ("li", "Configurar el reconocimiento de proxy para HTTPS."),

    ("h2", "5.4 Opcionales"),
    ("li", "Tipos de contenido en la ficha del apunte."),
    ("li", "Ordenar resultados por fecha o por materia."),
    ("li", "Recuperar contrasena y edicion de perfil."),

    ("h2", "6. Limitaciones conocidas"),
    ("li", "El bloqueo del contenido es de presentacion: si alguien conoce la ruta "
           "del archivo puede pedirla directamente."),
    ("li", "En desarrollo el cache del service worker puede mostrar un detalle sin "
           "el boton de descarga si se pierde la conexion."),
    ("li", "La base dentro de una carpeta sincronizada puede corromperse."),
    ("li", "Los avisos de contrasena debil aparecen junto al campo de repeticion, "
           "que es el comportamiento por defecto de Django."),
]


class Compositor:
    """Escribe el documento paginando solo cuando se acaba el espacio."""

    def __init__(self):
        self.fuente_titulo = ImageFont.truetype(str(FUENTES / "segoeuib.ttf"), 46)
        self.fuente_bajada = ImageFont.truetype(str(FUENTES / "segoeui.ttf"), 21)
        self.fuente_h2 = ImageFont.truetype(str(FUENTES / "segoeuib.ttf"), 25)
        self.fuente_p = ImageFont.truetype(str(FUENTES / "segoeui.ttf"), 19)
        self.fuente_li = ImageFont.truetype(str(FUENTES / "segoeui.ttf"), 19)
        self.paginas = []
        self.reiniciar()

    def reiniciar(self):
        self.imagen = Image.new("RGB", (ANCHO, ALTO), FONDO)
        self.lienzo = ImageDraw.Draw(self.imagen)
        self.y = MARGEN
        self.paginas.append(self.imagen)

    def alto_de_linea(self, fuente, factor=1.45):
        return int(fuente.size * factor)

    def envolver(self, texto, fuente, ancho):
        palabras, lineas, actual = texto.split(), [], ""
        for palabra in palabras:
            candidata = f"{actual} {palabra}".strip()
            if self.lienzo.textlength(candidata, font=fuente) <= ancho or not actual:
                actual = candidata
            else:
                lineas.append(actual)
                actual = palabra
        if actual:
            lineas.append(actual)
        return lineas

    def asegurar(self, alto):
        if self.y + alto > ALTO - MARGEN:
            self.reiniciar()

    def escribir(self, texto, fuente, color, sangria=0, factor=1.45):
        alto = self.alto_de_linea(fuente, factor)
        for linea in self.envolver(texto, fuente, ANCHO_UTIL - sangria):
            self.asegurar(alto)
            self.lienzo.text((MARGEN + sangria, self.y), linea, font=fuente, fill=color)
            self.y += alto

    def render(self):
        for estilo, texto in CONTENIDO:
            if estilo == "h1":
                self.escribir(texto, self.fuente_titulo, TINTA)
                self.y += 4
            elif estilo == "h2":
                self.asegurar(70)
                self.y += 16
                self.escribir(texto, self.fuente_h2, MARCA)
                self.y += 4
            elif estilo == "sub":
                self.escribir(texto, self.fuente_bajada, APAGADO, factor=1.5)
                self.y += 4
            elif estilo == "p":
                self.escribir(texto, self.fuente_p, TINTA, factor=1.5)
                self.y += 4
            elif estilo == "li":
                self.escribir(f"-  {texto}", self.fuente_li, TINTA, sangria=16, factor=1.45)
            elif estilo == "regla":
                self.asegurar(30)
                self.y += 10
                self.lienzo.rectangle(
                    [MARGEN, self.y, ANCHO - MARGEN, self.y + 2], fill=LINEA
                )
                self.y += 22
        return self.paginas


class Command(BaseCommand):
    help = "Genera el PDF de resumen de funcionalidades y mejoras proximas."

    def add_arguments(self, parser):
        parser.add_argument(
            "--salida",
            default="resumen_funcionalidades.pdf",
            help="Ruta del PDF, relativa a la raiz del proyecto.",
        )

    def handle(self, *args, **opciones):
        destino = Path(settings.BASE_DIR) / opciones["salida"]

        compositor = Compositor()
        paginas = compositor.render()

        total = len(paginas)
        for indice, pagina in enumerate(paginas, start=1):
            etiqueta = ImageFont.truetype(str(FUENTES / "segoeui.ttf"), 16)
            ImageDraw.Draw(pagina).text(
                (ANCHO - MARGEN - 40, ALTO - MARGEN + 16),
                f"{indice} / {total}",
                font=etiqueta,
                fill=APAGADO,
                anchor="ra",
            )

        paginas[0].save(
            destino,
            "PDF",
            resolution=DPI,
            save_all=True,
            append_images=paginas[1:],
        )

        self.stdout.write(self.style.SUCCESS(f"PDF generado: {destino} ({total} paginas)"))
