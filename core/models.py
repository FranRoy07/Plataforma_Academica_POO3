from django.contrib.auth.models import AbstractUser
from django.core.validators import FileExtensionValidator
from django.db import models
from django.urls import reverse

from .validators import validar_tamanio_pdf, validar_url_youtube


class UsuarioCustom(AbstractUser):
    carrera = models.CharField(max_length=100, blank=True)
    biografia = models.TextField(blank=True)
    foto_perfil = models.ImageField(
        upload_to="perfiles/", null=True, blank=True
    )

    def __str__(self):
        return self.get_full_name() or self.username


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
    carrera = models.CharField(max_length=100)
    anio = models.PositiveSmallIntegerField(choices=ANIOS, default=1)

    class Meta:
        ordering = ["anio", "nombre"]

    def __str__(self):
        return f"{self.codigo} - {self.nombre}"


class Profesor(models.Model):
    nombre = models.CharField(max_length=100)
    apellido = models.CharField(max_length=100)

    def __str__(self):
        return f"{self.nombre} {self.apellido}"


class Apunte(models.Model):
    titulo = models.CharField(max_length=200)
    descripcion = models.TextField()
    archivo = models.FileField(
        upload_to="apuntes_pdf/",
        validators=[FileExtensionValidator(allowed_extensions=["pdf"]), validar_tamanio_pdf],
    )
    url_youtube = models.URLField(
        blank=True,
        null=True,
        validators=[validar_url_youtube],
        help_text="Opcional. Se admiten links de youtube.com/watch?v=... o de youtu.be.",
    )
    titulo_video = models.CharField(
        max_length=200,
        blank=True,
        help_text="Título del video de YouTube, obtenido por oEmbed.",
    )
    canal_video = models.CharField(
        max_length=150,
        blank=True,
        help_text="Canal del video de YouTube, obtenido por oEmbed.",
    )
    preview_pdf = models.ImageField(
        upload_to="previews/",
        blank=True,
        null=True,
        help_text="Imagen de la primera página del PDF, para la vista previa.",
    )
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    resumen_ia = models.TextField(
        blank=True,
        help_text="Resumen generado a partir del título del video y la descripción.",
    )
    palabras_clave = models.CharField(
        max_length=300,
        blank=True,
        help_text="Palabras clave separadas por coma.",
    )
    usuario = models.ForeignKey(
        UsuarioCustom, on_delete=models.CASCADE, related_name="apuntes_publicados"
    )
    materia = models.ForeignKey(
        Materia, on_delete=models.CASCADE, related_name="apuntes"
    )
    profesor = models.ForeignKey(
        Profesor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="apuntes",
    )

    class Meta:
        ordering = ["-fecha_creacion"]
        indexes = [models.Index(fields=["-fecha_creacion"], name="apunte_fecha_idx")]

    def __str__(self):
        return self.titulo

    def get_absolute_url(self):
        return reverse("apunte_detail", kwargs={"pk": self.pk})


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
