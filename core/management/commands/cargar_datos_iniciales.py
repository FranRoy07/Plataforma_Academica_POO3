from django.core.management.base import BaseCommand

from core.models import (
    CARRERA_LICENCIATURA,
    CARRERA_REDES,
    CARRERA_WEB,
    Carrera,
    Materia,
    MateriaEnCarrera,
)

# (nombre, sigla, orden) de cada carrera de la facultad.
CARRERAS = [
    (CARRERA_LICENCIATURA, "LIC", 1),
    (CARRERA_REDES, "RED", 2),
    (CARRERA_WEB, "WEB", 3),
]

# Nombre canonico de cada materia, indexado por su codigo (clave estable).
# Las materias compartidas se cargan UNA sola vez y se enlazan a cada carrera
# con su año propio en el plan (ver PLAN).
NOMBRES = {
    # Compartidas / Licenciatura
    "TA": "Tecnología Aplicada",
    "AGA": "Álgebra y Geometría Analítica",
    "ALG": "Algoritmos y Estructura de Datos",
    "TSO": "Teoría de Sistemas y Organizaciones",
    "PR": "Problemática Regional",
    "AC1": "Arquitectura de Computadores I",
    "POO1": "Programación con Objetos I",
    "APD": "Análisis y Producción del Discurso",
    "MD": "Matemática Discreta",
    "ANALISIS": "Análisis Matemático I",
    "POO2": "Programación con Objetos II",
    "ELEC": "Electiva",
    "AC2": "Arquitectura de Computadores II",
    "LF": "Lenguajes Formales",
    "UCS": "Universidad, Ciencia y Sociedad",
    "IS1": "Ingeniería de Software I",
    "PE": "Probabilidad y Estadística",
    "SO": "Sistemas Operativos I",
    "BD": "Base de Datos I",
    "REDES": "Comunicación y Redes I",
    "AM2": "Análisis Matemático II",
    "BD2": "Base de Datos II",
    "REDES2": "Comunicación y Redes II",
    "IS2": "Ingeniería de Software II",
    "IUTW": "Interfaces de Usuario y Tecnologías Web",
    "POO3": "Programación con Objetos III",
    "MAT": "Matemática Aplicada",
    "ED": "Explotación de Datos",
    "TRED": "Taller de Redes",
    "SO2": "Sistemas Operativos II",
    "DEPI": "Dirección y Evaluación de Proyectos Informáticos",
    "AS": "Arquitectura de Software",
    "MSTD": "Modelos, Simulación y Teoría de la Decisión",
    "MINV": "Metodología de la Investigación",
    "PARAD": "Paradigmas de Programación",
    "LPROG": "Lenguajes de Programación",
    "INFRA": "Infraestructura de Sistemas",
    "DC": "Desarrollo de Compiladores",
    "IA": "Inteligencia Artificial",
    "PPRAC": "Práctica Profesional",
    "OPT1": "Optativa I",
    "ALSI": "Aspectos Legales y Sociales de la Informática",
    "IS3": "Ingeniería de Software III",
    "STRM": "Sistemas de Tiempo Real y Misión Crítica",
    "ECO1": "Economía I",
    "OPT2": "Optativa II",
    "SA": "Seguridad y Auditoría",
    "TEOC": "Teoría de la Computación",
    "AGO": "Administración y Gestión de las Organizaciones",
    "ECO2": "Economía II",
    "TF": "Trabajo Final",
    # Redes
    "CE": "Circuitos Electrónicos",
    "ME": "Medidas Electrónicas",
    "SRED": "Seguridad en Redes",
    "PCOM": "Programación en Comunicación",
    "ING1": "Inglés I",
    "PPS": "Práctica Profesional Supervisada",
    "TSOB": "Trabajo Social Obligatorio",
    # Web
    "PWEB1": "Programación Web I",
    "DGR": "Diseño Gráfico",
    "PWEB2": "Programación Web II",
    "TLEN": "Taller de Lenguajes",
    "PWEB3": "Programación Web III",
    "DMOV": "Dispositivos Móviles",
    "MAWEB": "Métodos Ágiles en la Web",
}

# Plan de estudios: por carrera, lista ordenada de (codigo, anio).
# El año vive en el enlace porque una materia compartida puede estar en años
# distintos segun la carrera (ver PR, ELEC, UCS, REDES2, OPT1).
LICENCIATURA = [
    ("TA", 1), ("AGA", 1), ("ALG", 1), ("TSO", 1), ("PR", 1),
    ("AC1", 1), ("POO1", 1), ("APD", 1), ("MD", 1),
    ("ANALISIS", 2), ("POO2", 2), ("ELEC", 2), ("AC2", 2), ("LF", 2),
    ("UCS", 2), ("IS1", 2), ("PE", 2), ("SO", 2), ("BD", 2), ("REDES", 2),
    ("AM2", 3), ("BD2", 3), ("REDES2", 3), ("IS2", 3), ("IUTW", 3),
    ("POO3", 3), ("MAT", 3), ("ED", 3), ("TRED", 3), ("SO2", 3),
    ("DEPI", 4), ("AS", 4), ("MSTD", 4), ("MINV", 4), ("PARAD", 4),
    ("LPROG", 4), ("INFRA", 4), ("DC", 4), ("IA", 4), ("PPRAC", 4),
    ("OPT1", 5), ("ALSI", 5), ("IS3", 5), ("STRM", 5), ("ECO1", 5),
    ("OPT2", 5), ("SA", 5), ("TEOC", 5), ("AGO", 5), ("ECO2", 5), ("TF", 5),
]

WEB = [
    ("PWEB1", 1), ("AGA", 1), ("TA", 1), ("ALG", 1), ("MD", 1), ("APD", 1),
    ("PR", 1), ("POO1", 1), ("AC1", 1), ("ELEC", 1),
    ("PWEB2", 2), ("BD", 2), ("POO2", 2), ("LF", 2), ("DGR", 2), ("SO", 2),
    ("TLEN", 2), ("IS1", 2), ("UCS", 2),
    ("PWEB3", 3), ("DMOV", 3), ("MAWEB", 3), ("OPT1", 3), ("PPS", 3),
    ("ING1", 3), ("TSOB", 3),
]

REDES = [
    ("AGA", 1), ("TA", 1), ("ALG", 1), ("MD", 1), ("APD", 1), ("POO1", 1),
    ("AC1", 1), ("CE", 1), ("ELEC", 1),
    ("REDES", 2), ("REDES2", 2), ("ME", 2), ("AC2", 2), ("ANALISIS", 2),
    ("PR", 2), ("BD", 2), ("PE", 2),
    ("PCOM", 3), ("TRED", 3), ("SRED", 3), ("UCS", 3), ("OPT1", 3),
    ("PPS", 3), ("ING1", 3), ("TSOB", 3),
]

PLAN = {
    CARRERA_LICENCIATURA: LICENCIATURA,
    CARRERA_REDES: REDES,
    CARRERA_WEB: WEB,
}


class Command(BaseCommand):
    help = "Carga las carreras y el plan de estudios (materias y enlaces)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--limpiar",
            action="store_true",
            help=(
                "Elimina las materias que no están en la lista y no tienen "
                "apuntes. Las que sí tienen apuntes se avisan y se conservan."
            ),
        )

    def handle(self, *args, **options):
        carreras = {}
        for nombre, sigla, orden in CARRERAS:
            carreras[nombre], _ = Carrera.objects.update_or_create(
                nombre=nombre, defaults={"sigla": sigla, "orden": orden}
            )
        self.stdout.write(
            self.style.SUCCESS(f"Carreras cargadas: {len(CARRERAS)}")
        )

        total_enlaces = 0
        for carrera_nombre, materias in PLAN.items():
            carrera = carreras[carrera_nombre]
            for codigo, anio in materias:
                materia, _ = Materia.objects.update_or_create(
                    codigo=codigo, defaults={"nombre": NOMBRES[codigo]}
                )
                MateriaEnCarrera.objects.update_or_create(
                    materia=materia,
                    carrera=carrera,
                    defaults={"anio": anio},
                )
                total_enlaces += 1
            self.stdout.write(
                self.style.SUCCESS(
                    f"{carrera.nombre}: {len(materias)} materias en el plan"
                )
            )
        self.stdout.write(
            self.style.SUCCESS(
                f"Enlaces materia-carrera cargados: {total_enlaces}"
            )
        )

        if options["limpiar"]:
            self._limpiar_materias()

    def _limpiar_materias(self):
        sobrantes = Materia.objects.exclude(codigo__in=NOMBRES)

        borradas = []
        conservadas = []
        for materia in sobrantes:
            if materia.apuntes.exists():
                conservadas.append(materia)
            else:
                borradas.append(materia)

        for materia in borradas:
            materia.delete()
        if borradas:
            self.stdout.write(
                self.style.WARNING(
                    "Materias eliminadas (sin apuntes): "
                    + ", ".join(m.codigo for m in borradas)
                )
            )
        for materia in conservadas:
            self.stdout.write(
                self.style.WARNING(
                    f"Materia conservada por tener apuntes: {materia.codigo} "
                    f"- {materia.nombre}"
                )
            )
        if not borradas and not conservadas:
            self.stdout.write("No hay materias sobrantes para limpiar.")
