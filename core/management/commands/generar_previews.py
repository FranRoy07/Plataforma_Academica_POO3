"""Genera la vista previa (primera pagina) de los PDFs ya subidos.

Sirve para los apuntes que se publicaron antes de que existiera la preview, o
para los que quedaron sin generar porque pypdfium2 no estaba instalado. Es
idempotente: `--rehacer` regenera las que ya existen.

    manage.py generar_previews
    manage.py generar_previews --rehacer
"""

from django.core.management.base import BaseCommand

from core.models import Apunte
from core.previews import generar_preview


class Command(BaseCommand):
    help = "Genera la imagen de la primera pagina de los PDFs publicados."

    def add_arguments(self, parser):
        parser.add_argument(
            "--rehacer",
            action="store_true",
            help="Vuelve a generar tambien las previews que ya existen.",
        )

    def handle(self, *args, **options):
        queryset = Apunte.objects.all()
        if not options["rehacer"]:
            queryset = queryset.filter(preview_pdf__isnull=True) | queryset.filter(
                preview_pdf=""
            )

        generadas = 0
        fallidas = 0
        for apunte in queryset.iterator():
            if generar_preview(apunte):
                apunte.save(update_fields=["preview_pdf"])
                generadas += 1
                self.stdout.write(f"Preview generada: {apunte.titulo}")
            else:
                fallidas += 1
                self.stdout.write(
                    self.style.WARNING(f"No se pudo generar: {apunte.titulo}")
                )

        self.stdout.write(
            self.style.SUCCESS(f"Previews generadas: {generadas} | fallidas: {fallidas}")
        )
