import urllib.parse

from django.contrib.auth.models import AbstractUser
from django.core.validators import FileExtensionValidator
from django.db import models
from django.urls import reverse

from .validators import (
    EXTENSIONES_PERMITIDAS,
    validar_tamanio_archivo,
    validar_tamanio_foto,
    validar_url_youtube,
)

CARRERA_LICENCIATURA = "Licenciatura en Informática"
CARRERA_REDES = "Tecnicatura en Redes Informáticas"
CARRERA_WEB = "Tecnicatura en Tecnologías Web"


class UsuarioCustom(AbstractUser):
    class Carreras(models.TextChoices):
        LICENCIATURA = CARRERA_LICENCIATURA, "Licenciatura en Informática"
        REDES = CARRERA_REDES, "Tecnicatura en Redes Informáticas"
        WEB = CARRERA_WEB, "Tecnicatura en Tecnologías Web"

    carrera = models.CharField(
        max_length=100, blank=True, choices=Carreras.choices
    )
    biografia = models.TextField(blank=True)
    foto_perfil = models.ImageField(
        upload_to="perfiles/",
        null=True,
        blank=True,
        validators=[
            FileExtensionValidator(allowed_extensions=["jpg", "jpeg", "png", "webp"]),
            validar_tamanio_foto,
        ],
    )

    def __str__(self):
        return self.get_full_name() or self.username

    @property
    def get_avatar_url(self):
        """Foto subida si existe; si no, un avatar ilustrado de DiceBear.

        La URL de DiceBear se arma aca como texto: el navegador carga la imagen
        del CDN, el servidor no toca la red.
        """
        if self.foto_perfil:
            return reverse("foto_perfil", kwargs={"username": self.username})
        seed = urllib.parse.quote(self.username or "anonimo")
        return f"https://api.dicebear.com/7.x/identicon/svg?seed={seed}"


class Carrera(models.Model):
    """Una de las carreras de la facultad (Licenciatura, Web, Redes)."""

    nombre = models.CharField(max_length=100, unique=True)
    sigla = models.CharField(max_length=20, blank=True)
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["orden", "nombre"]

    def __str__(self):
        return self.nombre


class Materia(models.Model):
    ANIOS = [
        (1, "1.º año"),
        (2, "2.º año"),
        (3, "3.º año"),
        (4, "4.º año"),
        (5, "5.º año"),
    ]

    nombre = models.CharField(max_length=150)
    codigo = models.CharField(max_length=20, unique=True)
    carreras = models.ManyToManyField(
        Carrera, through="MateriaEnCarrera", through_fields=("materia", "carrera"),
        related_name="materias", blank=True,
    )

    class Meta:
        ordering = ["nombre"]

    def __str__(self):
        return f"{self.codigo} - {self.nombre}"

    @property
    def anio_referencia(self):
        """Año mostrado cuando no hay contexto de carrera (fichas de apunte).

        Se prefiere el año de la Licenciatura; si la materia no pertenece a esa
        carrera, el menor de sus años. Devuelve None si no tiene carreras.
        """
        enlaces = list(self.carreras_en.all())
        for enlace in enlaces:
            if enlace.carrera.nombre == CARRERA_LICENCIATURA:
                return enlace.anio
        return min((enlace.anio for enlace in enlaces), default=None)

    def anio_en_carrera(self, carrera):
        """Año de esta materia en una carrera concreta, o None."""
        if not carrera:
            return None
        for enlace in self.carreras_en.all():
            if enlace.carrera_id == carrera.pk:
                return enlace.anio
        return None


class MateriaEnCarrera(models.Model):
    """Pertenencia de una materia a una carrera, con el año de ese plan.

    La misma materia puede estar en años distintos segun la carrera, por eso
    el año vive en el enlace y no en la materia.
    """

    materia = models.ForeignKey(
        Materia, on_delete=models.CASCADE, related_name="carreras_en"
    )
    carrera = models.ForeignKey(
        Carrera, on_delete=models.CASCADE, related_name="materias_en"
    )
    anio = models.PositiveSmallIntegerField(choices=Materia.ANIOS, default=1)

    class Meta:
        unique_together = [("materia", "carrera")]
        ordering = ["anio", "materia__nombre"]

    def __str__(self):
        return f"{self.materia.codigo} en {self.carrera} ({self.anio}.º)"


class Apunte(models.Model):
    titulo = models.CharField(max_length=200)
    descripcion = models.TextField()
    archivo = models.FileField(
        upload_to="apuntes_pdf/",
        validators=[
            FileExtensionValidator(allowed_extensions=EXTENSIONES_PERMITIDAS),
            validar_tamanio_archivo,
        ],
    )
    url_youtube = models.URLField(
        blank=True,
        null=True,
        validators=[validar_url_youtube],
        help_text="Opcional. Se admiten links de youtube.com/watch?v=..., de youtu.be, de /shorts/ y de /live/.",
    )
    preview_pdf = models.ImageField(
        upload_to="previews/",
        blank=True,
        null=True,
        help_text="Imagen de la primera página del PDF, para la vista previa.",
    )
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    es_publico = models.BooleanField(
        default=True,
        help_text="Si esta desmarcado, el apunte solo lo ve su autor.",
    )
    usuario = models.ForeignKey(
        UsuarioCustom, on_delete=models.CASCADE, related_name="apuntes_publicados"
    )
    materia = models.ForeignKey(
        Materia, on_delete=models.CASCADE, related_name="apuntes"
    )
    carrera = models.ForeignKey(
        Carrera,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="apuntes",
        help_text="Carrera bajo la cual se publico; define el año mostrado.",
    )

    class Meta:
        ordering = ["-fecha_creacion"]
        indexes = [models.Index(fields=["-fecha_creacion"], name="apunte_fecha_idx")]

    def __str__(self):
        return self.titulo

    def get_absolute_url(self):
        return reverse("apunte_detail", kwargs={"pk": self.pk})

    @property
    def anio_mostrado(self):
        """Año a mostrar en la ficha: el de la carrera del apunte o el de referencia."""
        anio = (
            self.materia.anio_en_carrera(self.carrera) if self.carrera_id else None
        )
        return anio or self.materia.anio_referencia

    @property
    def anio_mostrado_etiqueta(self):
        """Texto del año para las tarjetas, sin imprimir ``None.º``."""
        anio = self.anio_mostrado
        return f"{anio}.\u00ba" if anio else "Sin a\u00f1o"

    def es_visible_para(self, user):
        """True si el usuario puede ver este apunte (publico o es el autor/staff)."""
        if self.es_publico:
            return True
        return bool(
            user
            and user.is_authenticated
            and (self.usuario_id == user.id or user.is_staff)
        )


class CalificacionComentario(models.Model):
    PUNTUACION_CHOICES = [(value, str(value)) for value in range(1, 6)]

    apunte = models.ForeignKey(
        Apunte, on_delete=models.CASCADE, related_name="comentarios"
    )
    usuario = models.ForeignKey(
        UsuarioCustom, on_delete=models.CASCADE, related_name="calificaciones"
    )
    puntuacion = models.IntegerField(choices=PUNTUACION_CHOICES)
    comentario = models.TextField(blank=True)
    fecha = models.DateTimeField(auto_now_add=True)
    fecha_edicion = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Fecha de edici\u00f3n",
    )

    class Meta:
        ordering = ["-fecha"]
        verbose_name = "Calificación"
        verbose_name_plural = "Calificaciones"
        constraints = [
            models.UniqueConstraint(
                fields=["apunte", "usuario"],
                name="calificacion_unica_por_usuario",
            )
        ]

    def __str__(self):
        return f"{self.puntuacion}/5 - {self.apunte}"


class ArchivoApunte(models.Model):
    """Archivo adicional de un apunte (Parte 1, Practica, Teoria...)."""

    apunte = models.ForeignKey(
        Apunte, on_delete=models.CASCADE, related_name="archivos_adicionales"
    )
    titulo_archivo = models.CharField(max_length=150)
    archivo = models.FileField(
        upload_to="apuntes_archivos/",
        validators=[
            FileExtensionValidator(allowed_extensions=EXTENSIONES_PERMITIDAS),
            validar_tamanio_archivo,
        ],
    )
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["orden", "titulo_archivo"]
        verbose_name = "Archivo adicional"
        verbose_name_plural = "Archivos adicionales"

    def __str__(self):
        return f"{self.titulo_archivo} ({self.apunte})"


class Coleccion(models.Model):
    """Agrupacion de apuntes de un usuario, con visibilidad propia."""

    titulo = models.CharField(max_length=200)
    descripcion = models.TextField(blank=True)
    usuario = models.ForeignKey(
        UsuarioCustom, on_delete=models.CASCADE, related_name="colecciones"
    )
    es_publico = models.BooleanField(default=True)
    apuntes = models.ManyToManyField(
        Apunte, related_name="colecciones", blank=True
    )
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-fecha_creacion"]
        verbose_name = "Colección"
        verbose_name_plural = "Colecciones"

    def __str__(self):
        return self.titulo

    @property
    def apuntes_visibles(self):
        """Apuntes de la coleccion que corresponden mostrar publicamente.

        Una coleccion publica solo expone los apuntes publicos; los privados
        del autor que cuelguen de ella se filtran automaticamente.
        """
        if self.es_publico:
            return self.apuntes.filter(es_publico=True)
        return self.apuntes.all()


class Reporte(models.Model):
    """Reporte de contenido inapropiado (apunte, video o comentario)."""

    class Elementos(models.TextChoices):
        APUNTE = "apunte", "Apunte"
        VIDEO = "video", "Video"
        COMENTARIO = "comentario", "Comentario"

    class Motivos(models.TextChoices):
        OFENSIVO = "ofensivo", "Contenido ofensivo"
        SPAM = "spam", "Spam o publicidad"
        INAPROPIADO = "inapropiado", "Contenido inapropiado"
        OTRO = "otro", "Otro motivo"

    class Estados(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        REVISADO = "revisado", "Revisado"
        DESCARTADO = "descartado", "Descartado"

    elemento = models.CharField(max_length=20, choices=Elementos.choices)
    apunte = models.ForeignKey(
        Apunte,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="reportes",
    )
    comentario = models.ForeignKey(
        CalificacionComentario,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="reportes",
    )
    reportante = models.ForeignKey(
        UsuarioCustom, on_delete=models.CASCADE, related_name="reportes"
    )
    motivo = models.CharField(max_length=20, choices=Motivos.choices)
    detalle = models.TextField(blank=True)
    estado = models.CharField(
        max_length=20, choices=Estados.choices, default=Estados.PENDIENTE
    )
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-fecha"]
        verbose_name = "Reporte"
        verbose_name_plural = "Reportes"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(apunte__isnull=False, comentario__isnull=True)
                | models.Q(apunte__isnull=True, comentario__isnull=False),
                name="reporte_apunta_a_un_solo_objeto",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        elemento="comentario",
                        apunte__isnull=True,
                        comentario__isnull=False,
                    )
                    | models.Q(
                        elemento__in=["apunte", "video"],
                        apunte__isnull=False,
                        comentario__isnull=True,
                    )
                ),
                name="reporte_elemento_coherente",
            ),
        ]

    def __str__(self):
        return f"{self.get_elemento_display()} - {self.get_motivo_display()}"
