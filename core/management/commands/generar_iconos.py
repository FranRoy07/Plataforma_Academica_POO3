"""Genera los iconos PNG de la PWA a partir de una marca dibujada con Pillow.

Se ejecuta a mano cuando cambia el color de la marca o se agrega un tamaño nuevo.
Los PNG quedan versionados; no hace falta generarlos en cada arranque.
"""

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from PIL import Image, ImageDraw

COLOR_MARCA = (79, 70, 229)  # indigo, el mismo que --au-brand
COLOR_PAPEL = (255, 255, 255)

ICONOS = [
    # (nombre, lado, margen_relativo)
    ("icon-192.png", 192, 0.18),
    ("icon-512.png", 512, 0.18),
    ("apple-touch-icon.png", 180, 0.20),
    # Maskable: Android recorta hasta un 20% en circulo, asi que el dibujo
    # tiene que quedar dentro del area segura central.
    ("icon-maskable-512.png", 512, 0.32),
    ("favicon-32.png", 32, 0.14),
]


def dibujar_marca(lado, margen_relativo):
    """Dibuja un cuadrado redondeado con un apunte (hoja con lineas) centrado."""
    fondo = Image.new("RGB", (lado, lado), COLOR_MARCA)
    dibujo = ImageDraw.Draw(fondo)

    margen = int(lado * margen_relativo)
    ancho = lado - margen * 2

    # Hoja del apunte
    x0, y0 = margen, margen
    x1, y1 = lado - margen, lado - margen
    radio = max(2, int(ancho * 0.10))
    dibujo.rounded_rectangle((x0, y0, x1, y1), radius=radio, fill=COLOR_PAPEL)

    # Renglones
    grosor = max(1, int(ancho * 0.055))
    margen_interior = int(ancho * 0.18)
    largo = ancho - margen_interior * 2
    for indice in range(4):
        y = y0 + margen_interior + int(ancho * 0.26) * indice
        ancho_renglon = largo if indice < 3 else int(largo * 0.6)
        dibujo.rounded_rectangle(
            (
                x0 + margen_interior,
                y,
                x0 + margen_interior + ancho_renglon,
                y + grosor,
            ),
            radius=grosor // 2,
            fill=COLOR_MARCA,
        )

    return fondo


class Command(BaseCommand):
    help = "Genera los iconos PNG de la PWA en static/icons/."

    def handle(self, *args, **options):
        destino = Path(settings.STATICFILES_DIRS[0]) / "icons"
        destino.mkdir(parents=True, exist_ok=True)

        for nombre, lado, margen in ICONOS:
            imagen = dibujar_marca(lado, margen)
            ruta = destino / nombre
            imagen.save(ruta, format="PNG", optimize=True)
            self.stdout.write(f"  {ruta.relative_to(settings.BASE_DIR)} ({lado}x{lado})")

        self.stdout.write(self.style.SUCCESS(f"Listo: {len(ICONOS)} iconos en {destino}."))