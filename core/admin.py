from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Apunte, CalificacionComentario, Materia, Profesor, UsuarioCustom


@admin.register(UsuarioCustom)
class UsuarioCustomAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ("Perfil académico", {"fields": ("carrera", "biografia", "foto_perfil")}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Perfil académico", {"fields": ("carrera", "biografia", "foto_perfil")}),
    )
    list_display = ("username", "email", "first_name", "last_name", "carrera", "is_staff")
    list_filter = ("carrera", "is_staff", "is_active")
    search_fields = ("username", "email", "first_name", "last_name", "carrera")


@admin.register(Materia)
class MateriaAdmin(admin.ModelAdmin):
    list_display = ("codigo", "nombre", "carrera")
    list_filter = ("carrera",)
    search_fields = ("codigo", "nombre")
    ordering = ("nombre",)


@admin.register(Profesor)
class ProfesorAdmin(admin.ModelAdmin):
    list_display = ("apellido", "nombre")
    search_fields = ("nombre", "apellido")
    ordering = ("apellido", "nombre")


@admin.register(Apunte)
class ApunteAdmin(admin.ModelAdmin):
    list_display = ("titulo", "materia", "usuario", "fecha_creacion")
    list_filter = ("materia", "fecha_creacion")
    search_fields = ("titulo", "descripcion", "usuario__username", "materia__nombre")
    autocomplete_fields = ("materia", "profesor")
    date_hierarchy = "fecha_creacion"
    readonly_fields = ("fecha_creacion",)
    list_select_related = ("materia", "usuario")


@admin.register(CalificacionComentario)
class CalificacionComentarioAdmin(admin.ModelAdmin):
    list_display = ("apunte", "usuario", "puntuacion", "fecha")
    list_filter = ("puntuacion", "fecha")
    autocomplete_fields = ("apunte",)
    search_fields = ("apunte__titulo", "usuario__username", "comentario")
    list_select_related = ("apunte", "usuario")