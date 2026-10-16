"""Siembra las carreras y enlaza las materias/apuntes que ya existian.

Las materias viejas tenian una sola carrera y un solo año; aca se copian al
modelo intermedio MateriaEnCarrera. Los planes completos (con las materias
compartidas y sus años por carrera) los aplica despues ``cargar_datos_iniciales``.
"""

from django.db import migrations

CARRERAS = [
    ("Licenciatura en Informática", "LIC", 1),
    ("Tecnicatura en Redes Informáticas", "RED", 2),
    ("Tecnicatura en Tecnologías Web", "WEB", 3),
]


def cargar(apps, schema_editor):
    Carrera = apps.get_model("core", "Carrera")
    Materia = apps.get_model("core", "Materia")
    MateriaEnCarrera = apps.get_model("core", "MateriaEnCarrera")
    Apunte = apps.get_model("core", "Apunte")

    por_nombre = {}
    for nombre, sigla, orden in CARRERAS:
        carrera, _ = Carrera.objects.get_or_create(
            nombre=nombre, defaults={"sigla": sigla, "orden": orden}
        )
        por_nombre[nombre] = carrera

    for materia in Materia.objects.all():
        carrera = por_nombre.get(materia.carrera)
        if not carrera:
            continue
        MateriaEnCarrera.objects.get_or_create(
            materia=materia,
            carrera=carrera,
            defaults={"anio": materia.anio},
        )

    for apunte in Apunte.objects.select_related("usuario"):
        carrera = por_nombre.get(apunte.usuario.carrera)
        if carrera:
            apunte.carrera = carrera
            apunte.save(update_fields=["carrera"])


def revertir(apps, schema_editor):
    Carrera = apps.get_model("core", "Carrera")
    Carrera.objects.filter(nombre__in=[nombre for nombre, _, _ in CARRERAS]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0009_carrera_apunte_es_publico_alter_apunte_archivo_and_more"),
    ]

    operations = [
        migrations.RunPython(cargar, revertir),
    ]
