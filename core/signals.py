"""Limpieza de archivos fisicos cuando cambia o se borra un modelo.

Los FileField/ImageField no eliminan el archivo del almacenamiento al borrar la
fila ni al reemplazar el valor: sin esto quedan PDFs, previews y fotos huerfanas
ocupando disco. La vista de perfil ya borraba su foto; estos signals cubren el
admin, los borrados en cascada y los formularios de archivos adicionales.
"""

import logging

from django.db.models.signals import post_delete, pre_save
from django.dispatch import receiver

from .models import Apunte, ArchivoApunte, UsuarioCustom

logger = logging.getLogger(__name__)


def _borrar(archivo):
    """Borra el archivo fisico sin romper el guardado si ya no existe."""
    if not archivo or not archivo.name:
        return
    try:
        archivo.storage.delete(archivo.name)
    except Exception as error:  # noqa: BLE001 - limpieza best-effort
        logger.warning("No se pudo borrar %s: %s", archivo.name, error)


@receiver(pre_save, sender=Apunte)
def borrar_archivos_reemplazados_de_apunte(sender, instance, **kwargs):
    if not instance.pk:
        return
    try:
        anterior = Apunte.objects.only("archivo", "preview_pdf").get(pk=instance.pk)
    except Apunte.DoesNotExist:
        return

    if anterior.archivo and anterior.archivo.name != instance.archivo.name:
        _borrar(anterior.archivo)
    if anterior.preview_pdf and anterior.preview_pdf.name != instance.preview_pdf.name:
        _borrar(anterior.preview_pdf)


@receiver(post_delete, sender=Apunte)
def borrar_archivos_de_apunte(sender, instance, **kwargs):
    _borrar(instance.archivo)
    _borrar(instance.preview_pdf)


@receiver(pre_save, sender=ArchivoApunte)
def borrar_archivo_adjunto_reemplazado(sender, instance, **kwargs):
    if not instance.pk:
        return
    try:
        anterior = ArchivoApunte.objects.only("archivo").get(pk=instance.pk)
    except ArchivoApunte.DoesNotExist:
        return
    if anterior.archivo and anterior.archivo.name != instance.archivo.name:
        _borrar(anterior.archivo)


@receiver(post_delete, sender=ArchivoApunte)
def borrar_archivo_adjunto(sender, instance, **kwargs):
    _borrar(instance.archivo)


@receiver(pre_save, sender=UsuarioCustom)
def borrar_foto_reemplazada(sender, instance, **kwargs):
    if not instance.pk:
        return
    try:
        anterior = UsuarioCustom.objects.only("foto_perfil").get(pk=instance.pk)
    except UsuarioCustom.DoesNotExist:
        return
    if anterior.foto_perfil and anterior.foto_perfil.name != instance.foto_perfil.name:
        _borrar(anterior.foto_perfil)


@receiver(post_delete, sender=UsuarioCustom)
def borrar_foto_de_usuario(sender, instance, **kwargs):
    _borrar(instance.foto_perfil)
