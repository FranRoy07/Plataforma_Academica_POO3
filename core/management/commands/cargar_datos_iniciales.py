from django.core.management.base import BaseCommand

from core.models import Materia, Profesor

CARRERA = "Licenciatura en Informática"

# (codigo, nombre, anio)
MATERIAS = [
    # 1.º año
    ("TA", "Tecnología Aplicada", 1),
    ("AGA", "Álgebra y Geometría Analítica", 1),
    ("ALG", "Algoritmo y Estructura de Datos", 1),
    ("TSO", "Teoría de Sistemas y Organizaciones", 1),
    ("PR", "Problemática Regional", 1),
    ("AC1", "Arquitectura de Computadores I", 1),
    ("POO1", "Programación con Objetos I", 1),
    ("APD", "Análisis y Producción del Discurso", 1),
    ("MD", "Matemática Discreta", 1),
    # 2.º año
    ("ANALISIS", "Análisis Matemático I", 2),
    ("POO2", "Programación con Objetos II", 2),
    ("ELEC", "Electiva", 2),
    ("AC2", "Arquitectura de Computadores II", 2),
    ("LF", "Lenguajes Formales", 2),
    ("UCS", "Universidad, Ciencia y Sociedad", 2),
    ("IS1", "Ingeniería de Software I", 2),
    ("PE", "Probabilidad y Estadística", 2),
    ("SO", "Sistemas Operativos I", 2),
    ("BD", "Base de Datos I", 2),
    ("REDES", "Comunicación y Redes I", 2),
    # 3.º año
    ("AM2", "Análisis Matemático II", 3),
    ("BD2", "Base de Datos II", 3),
    ("REDES2", "Comunicación y Redes II", 3),
    ("IS2", "Ingeniería de Software II", 3),
    ("IUTW", "Interfaces de Usuario y Tecnologías Web", 3),
    ("POO3", "Programación con Objetos III", 3),
    ("MAT", "Matemática Aplicada", 3),
    ("ED", "Explotación de Datos", 3),
    ("TRED", "Taller de Redes", 3),
    ("SO2", "Sistemas Operativos II", 3),
    # 4.º año
    ("DEPI", "Dirección y Evaluación de Proyectos Informáticos", 4),
    ("AS", "Arquitectura de Software", 4),
    ("MSTD", "Modelos, Simulación y Teoría de la Decisión", 4),
    ("MINV", "Metodología de la Investigación", 4),
    ("PARAD", "Paradigmas de Programación", 4),
    ("LPROG", "Lenguajes de Programación", 4),
    ("INFRA", "Infraestructura de Sistemas", 4),
    ("DC", "Desarrollo de Compiladores", 4),
    ("IA", "Inteligencia Artificial", 4),
    ("PPRAC", "Práctica Profesional", 4),
    # 5.º año
    ("OPT1", "Optativa I", 5),
    ("ALSI", "Aspectos Legales y Sociales de la Informática", 5),
    ("IS3", "Ingeniería de Software III", 5),
    ("STRM", "Sistemas de Tiempo Real y Misión Crítica", 5),
    ("ECO1", "Economía I", 5),
    ("OPT2", "Optativa II", 5),
    ("SA", "Seguridad y Auditoría", 5),
    ("TEOC", "Teoría de la Computación", 5),
    ("AGO", "Administración y Gestión de las Organizaciones", 5),
    ("ECO2", "Economía II", 5),
    ("TF", "Trabajo Final", 5),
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
        for codigo, nombre, anio in MATERIAS:
            Materia.objects.update_or_create(
                codigo=codigo,
                defaults={"nombre": nombre, "carrera": CARRERA, "anio": anio},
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
        codigos = {codigo for codigo, _, _ in MATERIAS}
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
