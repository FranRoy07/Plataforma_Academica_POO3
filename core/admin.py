from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Apunte, CalificacionComentario, Materia, Profesor, UsuarioCustom
from .validators import es_url_youtube


@admin.register(UsuarioCustom)
class UsuarioCustomAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ("Perfil académico", {"fields": ("carrera", "biografia", "foto_perfil")}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Perfil académico", {"fields": ("carrera", "biografia", "foto_perfil")}),
    )
    list_display = (
        "username",
        "email",
        "first_name",
        "last_name",
        "carrera",
        "is_staff",
        "date_joined",
    )
    list_filter = ("carrera", "is_staff", "is_active")
    search_fields = ("username", "email", "first_name", "last_name", "carrera")


@admin.register(Materia)
class MateriaAdmin(admin.ModelAdmin):
    list_display = ("codigo", "nombre", "anio", "carrera")
    list_filter = ("anio", "carrera")
    search_fields = ("codigo", "nombre")
    ordering = ("anio", "nombre")


@admin.register(Profesor)
class ProfesorAdmin(admin.ModelAdmin):
    list_display = ("apellido", "nombre")
    search_fields = ("nombre", "apellido")
    ordering = ("apellido", "nombre")


@admin.register(Apunte)
class ApunteAdmin(admin.ModelAdmin):
    list_display = (
        "titulo",
        "usuario",
        "materia",
        "profesor",
        "fecha_creacion",
        "tiene_archivo",
        "tiene_youtube",
    )
    list_filter = ("materia__anio", "materia", "profesor", "fecha_creacion")
    search_fields = ("titulo", "descripcion", "usuario__username", "materia__nombre")
    autocomplete_fields = ("materia", "profesor")
    date_hierarchy = "fecha_creacion"
    readonly_fields = ("fecha_creacion", "resumen_ia", "palabras_clave", "titulo_video", "canal_video")
    list_select_related = ("materia", "usuario", "profesor")

    @admin.display(boolean=True, description="PDF")
    def tiene_archivo(self, obj):
        """Permite ver de un vistazo si el apunte tiene PDF subido."""
        return bool(obj.archivo)

    @admin.display(boolean=True, description="Video")
    def tiene_youtube(self, obj):
        """Permite ver de un vistazo si el apunte tiene video de YouTube."""
        return es_url_youtube(obj.url_youtube)


@admin.register(CalificacionComentario)
class CalificacionComentarioAdmin(admin.ModelAdmin):
    list_display = ("apunte", "usuario", "puntuacion", "fecha")
    list_filter = ("puntuacion", "fecha")
    autocomplete_fields = ("apunte",)
    search_fields = ("apunte__titulo", "usuario__username", "comentario")
    list_select_related = ("apunte", "usuario")