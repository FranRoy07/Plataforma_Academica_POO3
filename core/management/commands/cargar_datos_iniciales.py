from django.core.management.base import BaseCommand

from core.models import (
    CARRERA_LICENCIATURA,
    CARRERA_REDES,
    CARRERA_WEB,
    Materia,
    Profesor,
)

# (codigo, nombre, anio, carrera)
MATERIAS = [
    # ---------------- Licenciatura en Informática ----------------
    # 1.º año
    ("TA", "Tecnología Aplicada", 1, CARRERA_LICENCIATURA),
    ("AGA", "Álgebra y Geometría Analítica", 1, CARRERA_LICENCIATURA),
    ("ALG", "Algoritmo y Estructura de Datos", 1, CARRERA_LICENCIATURA),
    ("TSO", "Teoría de Sistemas y Organizaciones", 1, CARRERA_LICENCIATURA),
    ("PR", "Problemática Regional", 1, CARRERA_LICENCIATURA),
    ("AC1", "Arquitectura de Computadores I", 1, CARRERA_LICENCIATURA),
    ("POO1", "Programación con Objetos I", 1, CARRERA_LICENCIATURA),
    ("APD", "Análisis y Producción del Discurso", 1, CARRERA_LICENCIATURA),
    ("MD", "Matemática Discreta", 1, CARRERA_LICENCIATURA),
    # 2.º año
    ("ANALISIS", "Análisis Matemático I", 2, CARRERA_LICENCIATURA),
    ("POO2", "Programación con Objetos II", 2, CARRERA_LICENCIATURA),
    ("ELEC", "Electiva", 2, CARRERA_LICENCIATURA),
    ("AC2", "Arquitectura de Computadores II", 2, CARRERA_LICENCIATURA),
    ("LF", "Lenguajes Formales", 2, CARRERA_LICENCIATURA),
    ("UCS", "Universidad, Ciencia y Sociedad", 2, CARRERA_LICENCIATURA),
    ("IS1", "Ingeniería de Software I", 2, CARRERA_LICENCIATURA),
    ("PE", "Probabilidad y Estadística", 2, CARRERA_LICENCIATURA),
    ("SO", "Sistemas Operativos I", 2, CARRERA_LICENCIATURA),
    ("BD", "Base de Datos I", 2, CARRERA_LICENCIATURA),
    ("REDES", "Comunicación y Redes I", 2, CARRERA_LICENCIATURA),
    # 3.º año
    ("AM2", "Análisis Matemático II", 3, CARRERA_LICENCIATURA),
    ("BD2", "Base de Datos II", 3, CARRERA_LICENCIATURA),
    ("REDES2", "Comunicación y Redes II", 3, CARRERA_LICENCIATURA),
    ("IS2", "Ingeniería de Software II", 3, CARRERA_LICENCIATURA),
    ("IUTW", "Interfaces de Usuario y Tecnologías Web", 3, CARRERA_LICENCIATURA),
    ("POO3", "Programación con Objetos III", 3, CARRERA_LICENCIATURA),
    ("MAT", "Matemática Aplicada", 3, CARRERA_LICENCIATURA),
    ("ED", "Explotación de Datos", 3, CARRERA_LICENCIATURA),
    ("TRED", "Taller de Redes", 3, CARRERA_LICENCIATURA),
    ("SO2", "Sistemas Operativos II", 3, CARRERA_LICENCIATURA),
    # 4.º año
    ("DEPI", "Dirección y Evaluación de Proyectos Informáticos", 4, CARRERA_LICENCIATURA),
    ("AS", "Arquitectura de Software", 4, CARRERA_LICENCIATURA),
    ("MSTD", "Modelos, Simulación y Teoría de la Decisión", 4, CARRERA_LICENCIATURA),
    ("MINV", "Metodología de la Investigación", 4, CARRERA_LICENCIATURA),
    ("PARAD", "Paradigmas de Programación", 4, CARRERA_LICENCIATURA),
    ("LPROG", "Lenguajes de Programación", 4, CARRERA_LICENCIATURA),
    ("INFRA", "Infraestructura de Sistemas", 4, CARRERA_LICENCIATURA),
    ("DC", "Desarrollo de Compiladores", 4, CARRERA_LICENCIATURA),
    ("IA", "Inteligencia Artificial", 4, CARRERA_LICENCIATURA),
    ("PPRAC", "Práctica Profesional", 4, CARRERA_LICENCIATURA),
    # 5.º año
    ("OPT1", "Optativa I", 5, CARRERA_LICENCIATURA),
    ("ALSI", "Aspectos Legales y Sociales de la Informática", 5, CARRERA_LICENCIATURA),
    ("IS3", "Ingeniería de Software III", 5, CARRERA_LICENCIATURA),
    ("STRM", "Sistemas de Tiempo Real y Misión Crítica", 5, CARRERA_LICENCIATURA),
    ("ECO1", "Economía I", 5, CARRERA_LICENCIATURA),
    ("OPT2", "Optativa II", 5, CARRERA_LICENCIATURA),
    ("SA", "Seguridad y Auditoría", 5, CARRERA_LICENCIATURA),
    ("TEOC", "Teoría de la Computación", 5, CARRERA_LICENCIATURA),
    ("AGO", "Administración y Gestión de las Organizaciones", 5, CARRERA_LICENCIATURA),
    ("ECO2", "Economía II", 5, CARRERA_LICENCIATURA),
    ("TF", "Trabajo Final", 5, CARRERA_LICENCIATURA),
    # ---------------- Tecnicatura en Redes Informáticas ----------------
    # Solo las que la Licenciatura no tiene: las compartidas se reutilizan
    # (mismo nombre, misma fila — el código es la clave de update_or_create).
    # 1.º año
    ("CE", "Circuitos Electrónicos", 1, CARRERA_REDES),
    # 2.º año
    ("ME", "Medidas Electrónicas", 2, CARRERA_REDES),
    # 3.º año
    ("SRED", "Seguridad en Redes", 3, CARRERA_REDES),
    ("PCOM", "Programación en Comunicación", 3, CARRERA_REDES),
    ("ING1", "Inglés I", 3, CARRERA_REDES),
    ("PPS", "Práctica Profesional Supervisada", 3, CARRERA_REDES),
    # "TSOB" es nuevo porque "TSO" ya es "Teoría de Sistemas y Organizaciones".
    ("TSOB", "Trabajo Social Obligatorio", 3, CARRERA_REDES),
    # ---------------- Tecnicatura en Tecnologías Web ----------------
    # 1.º año
    ("PWEB1", "Programación Web I", 1, CARRERA_WEB),
    # 2.º año
    ("DGR", "Diseño Gráfico", 2, CARRERA_WEB),
    ("PWEB2", "Programación Web II", 2, CARRERA_WEB),
    ("TLEN", "Taller de Lenguajes", 2, CARRERA_WEB),
    # 3.º año
    ("PWEB3", "Programación Web III", 3, CARRERA_WEB),
    ("DMOV", "Dispositivos Móviles", 3, CARRERA_WEB),
    ("MAWEB", "Métodos Ágiles en la Web", 3, CARRERA_WEB),
]

PROFESORES = [
    ("Ana", "Gómez"),
    ("Luis", "Fernández"),
    ("María", "Sosa"),
    ("Carlos", "Ruiz"),
]


class Command(BaseCommand):
    help = "Carga las materias y, opcionalmente, profesores de ejemplo."

    def add_arguments(self, parser):
        parser.add_argument(
            "--con-profesores",
            action="store_true",
            help="Crea también profesores de ejemplo.",
        )
        parser.add_argument(
            "--limpiar",
            action="store_true",
            help=(
                "Elimina las materias que no están en la lista y no tienen "
                "apuntes. Las que sí tienen apuntes se avisan y se conservan."
            ),
        )

    def handle(self, *args, **options):
        for codigo, nombre, anio, carrera in MATERIAS:
            Materia.objects.update_or_create(
                codigo=codigo,
                defaults={"nombre": nombre, "carrera": carrera, "anio": anio},
            )
        self.stdout.write(
            self.style.SUCCESS(f"Materias cargadas: {len(MATERIAS)}")
        )

        if options["con_profesores"]:
            for nombre, apellido in PROFESORES:
                Profesor.objects.get_or_create(nombre=nombre, apellido=apellido)
            self.stdout.write(
                self.style.SUCCESS(f"Profesores cargados: {len(PROFESORES)}")
            )

        if options["limpiar"]:
            self._limpiar_materias()

    def _limpiar_materias(self):
        codigos = {codigo for codigo, _, _, _ in MATERIAS}
        sobrantes = Materia.objects.exclude(codigo__in=codigos)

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