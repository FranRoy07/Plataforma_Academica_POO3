from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import (
    Apunte,
    ArchivoApunte,
    CalificacionComentario,
    Carrera,
    Coleccion,
    Materia,
    MateriaEnCarrera,
    Reporte,
    UsuarioCustom,
)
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


@admin.register(Carrera)
class CarreraAdmin(admin.ModelAdmin):
    list_display = ("nombre", "sigla", "orden")
    search_fields = ("nombre", "sigla")
    ordering = ("orden", "nombre")


class MateriaEnCarreraInline(admin.TabularInline):
    model = MateriaEnCarrera
    extra = 0


@admin.register(Materia)
class MateriaAdmin(admin.ModelAdmin):
    list_display = ("codigo", "nombre", "carreras_listado")
    list_filter = ("carreras", "carreras_en__anio")
    search_fields = ("codigo", "nombre")
    ordering = ("nombre",)
    inlines = [MateriaEnCarreraInline]

    @admin.display(description="Carreras")
    def carreras_listado(self, obj):
        return ", ".join(c.nombre for c in obj.carreras.all())


class ArchivoApunteInline(admin.TabularInline):
    model = ArchivoApunte
    extra = 0


@admin.register(Apunte)
class ApunteAdmin(admin.ModelAdmin):
    list_display = (
        "titulo",
        "usuario",
        "materia",
        "carrera",
        "es_publico",
        "fecha_creacion",
        "tiene_archivo",
        "tiene_youtube",
    )
    list_filter = ("es_publico", "carrera", "materia", "fecha_creacion")
    search_fields = ("titulo", "descripcion", "usuario__username", "materia__nombre")
    autocomplete_fields = ("materia",)
    date_hierarchy = "fecha_creacion"
    readonly_fields = ("fecha_creacion",)
    list_select_related = ("materia", "usuario", "carrera")
    inlines = [ArchivoApunteInline]

    @admin.display(boolean=True, description="Archivo")
    def tiene_archivo(self, obj):
        """Permite ver de un vistazo si el apunte tiene archivo subido."""
        return bool(obj.archivo)

    @admin.display(boolean=True, description="Video")
    def tiene_youtube(self, obj):
        """Permite ver de un vistazo si el apunte tiene video de YouTube."""
        return es_url_youtube(obj.url_youtube)


@admin.register(CalificacionComentario)
class CalificacionComentarioAdmin(admin.ModelAdmin):
    list_display = ("apunte", "usuario", "puntuacion", "fecha", "fecha_edicion")
    list_filter = ("puntuacion", "fecha", "fecha_edicion")
    autocomplete_fields = ("apunte",)
    search_fields = ("apunte__titulo", "usuario__username", "comentario")
    list_select_related = ("apunte", "usuario")


@admin.register(Coleccion)
class ColeccionAdmin(admin.ModelAdmin):
    list_display = ("titulo", "usuario", "es_publico", "cantidad_apuntes", "fecha_creacion")
    list_filter = ("es_publico", "fecha_creacion")
    search_fields = ("titulo", "descripcion", "usuario__username")
    filter_horizontal = ("apuntes",)
    list_select_related = ("usuario",)

    @admin.display(description="Apuntes")
    def cantidad_apuntes(self, obj):
        return obj.apuntes.count()


@admin.register(Reporte)
class ReporteAdmin(admin.ModelAdmin):
    list_display = ("elemento", "motivo", "reportante", "estado", "fecha")
    list_filter = ("estado", "motivo", "elemento", "fecha")
    search_fields = (
        "detalle",
        "reportante__username",
        "apunte__titulo",
        "comentario__comentario",
    )
    list_select_related = ("reportante", "apunte", "comentario")
    actions = ("marcar_revisado", "marcar_descartado")

    @admin.action(description="Marcar seleccionados como Revisado")
    def marcar_revisado(self, request, queryset):
        queryset.update(estado=Reporte.Estados.REVISADO)

    @admin.action(description="Marcar seleccionados como Descartado")
    def marcar_descartado(self, request, queryset):
        queryset.update(estado=Reporte.Estados.DESCARTADO)
