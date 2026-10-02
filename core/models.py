from django.contrib.auth.models import AbstractUser
from django.core.validators import FileExtensionValidator
from django.db import models
from django.urls import reverse

from .validators import validar_tamanio_pdf


class UsuarioCustom(AbstractUser):
    carrera = models.CharField(max_length=100, blank=True)
    biografia = models.TextField(blank=True)
    foto_perfil = models.ImageField(
        upload_to="perfiles/", null=True, blank=True
    )

    def __str__(self):
        return self.get_full_name() or self.username


class Materia(models.Model):
    nombre = models.CharField(max_length=150)
    codigo = models.CharField(max_length=20, unique=True)
    carrera = models.CharField(max_length=100)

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
    url_youtube = models.URLField(blank=True, null=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True)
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

    def __str__(self):
        return f"{self.puntuacion}/5 - {self.apunte}"
