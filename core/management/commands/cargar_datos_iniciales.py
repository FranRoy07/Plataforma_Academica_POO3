"""Carga las materias (y opcionalmente profesores) que la app necesita para funcionar.

Apunte.materia es obligatorio y no hay UI para crear materias, asi que sin esto
el formulario de subida queda con un select vacio y nadie puede publicar.

El comando es idempotente: se puede reejecutar cuantas veces quieras sin
generar duplicados. Editá la lista MATERIAS para adaptarla a tu carrera.
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from core.models import Materia, Profesor

# Editá esta lista para que coincida con tu plan de estudios.
MATERIAS = [
    # (codigo, nombre, carrera)
    ("POO3", "Programación Orientada a Objetos III", "Ingeniería en Sistemas"),
    ("POO1", "Programación Orientada a Objetos I", "Ingeniería en Sistemas"),
    ("POO2", "Programación Orientada a Objetos II", "Ingeniería en Sistemas"),
    ("BD", "Base de Datos", "Ingeniería en Sistemas"),
    ("BD2", "Base de Datos Avanzada", "Ingeniería en Sistemas"),
    ("REDES", "Redes y Telecomunicaciones", "Ingeniería en Sistemas"),
    ("SO", "Sistemas Operativos", "Ingeniería en Sistemas"),
    ("ALG", "Algoritmos y Estructuras de Datos", "Ingeniería en Sistemas"),
    ("ANALISIS", "Análisis Matemático", "Ingeniería en Sistemas"),
    ("FISICA", "Física II", "Ingeniería en Sistemas"),
]

# Opcional, se cargan solo con --con-profesores. Reemplazá por los reales.
PROFESORES = [
    # (nombre, apellido)
    ("Docente", "Ejemplo"),
    ("Docente", "Demo"),
]


class Command(BaseCommand):
    help = "Carga las materias basicas para que la aplicacion sea usable."

    def add_arguments(self, parser):
        parser.add_argument(
            "--con-profesores",
            action="store_true",
            help="Tambien crea profesores de ejemplo (util para probar el selector).",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        creadas, actualizadas = 0, 0
        for codigo, nombre, carrera in MATERIAS:
            _, fue_creado = Materia.objects.update_or_create(
                codigo=codigo,
                defaults={"nombre": nombre, "carrera": carrera},
            )
            creadas += fue_creado
            actualizadas += not fue_creado

        self.stdout.write(
            self.style.SUCCESS(
                f"Materias: {creadas} creadas, {actualizadas} actualizadas."
            )
        )

        if not options["con_profesores"]:
            return

        prof_creados, prof_actualizados = 0, 0
        for nombre, apellido in PROFESORES:
            _, fue_creado = Profesor.objects.update_or_create(
                nombre=nombre, apellido=apellido
            )
            prof_creados += fue_creado
            prof_actualizados += not fue_creado

        self.stdout.write(
            self.style.SUCCESS(
                f"Profesores: {prof_creados} creados, {prof_actualizados} actualizados."
            )
        )