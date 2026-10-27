from django.contrib.auth import views as auth_views
from django.urls import path

from . import views
from .forms import LoginForm, NuevaPasswordForm, RecuperarPasswordForm

urlpatterns = [
    path("", views.ApunteListView.as_view(), name="home"),
    path("healthz/", views.HealthzView.as_view(), name="healthz"),
    path("sw.js", views.ServiceWorkerView.as_view(), name="service_worker"),
    path(
        "api/buscar-academico/",
        views.BuscarAcademicoView.as_view(),
        name="buscar_academico",
    ),
    path("registro/", views.RegistroView.as_view(), name="registro"),
    path(
        "login/",
        auth_views.LoginView.as_view(
            template_name="login.html", authentication_form=LoginForm
        ),
        name="login",
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("perfil/", views.PerfilView.as_view(), name="perfil"),
    path("perfil/editar/", views.PerfilEditView.as_view(), name="perfil_editar"),
    path(
        "perfiles/<str:username>/",
        views.PerfilPublicoView.as_view(),
        name="perfil_publico",
    ),
    path(
        "perfiles/<str:username>/foto/",
        views.FotoPerfilView.as_view(),
        name="foto_perfil",
    ),
    # Colecciones de apuntes.
    path("colecciones/", views.ColeccionListView.as_view(), name="colecciones"),
    path(
        "colecciones/explorar/",
        views.ColeccionExplorarListView.as_view(),
        name="colecciones_explorar",
    ),
    path(
        "colecciones/nueva/",
        views.ColeccionCreateView.as_view(),
        name="coleccion_nueva",
    ),
    path(
        "colecciones/<int:pk>/",
        views.ColeccionDetailView.as_view(),
        name="coleccion_detail",
    ),
    path(
        "colecciones/<int:pk>/editar/",
        views.ColeccionUpdateView.as_view(),
        name="coleccion_editar",
    ),
    path(
        "colecciones/<int:pk>/borrar/",
        views.ColeccionDeleteView.as_view(),
        name="coleccion_borrar",
    ),
    path(
        "colecciones/<int:pk>/apuntes/<int:apunte_pk>/",
        views.ColeccionAlternarApunteView.as_view(),
        name="coleccion_alternar_apunte",
    ),
    # Reportes de contenido.
    path("reportes/", views.ReporteListView.as_view(), name="reportes"),
    path(
        "reportes/<str:tipo>/<int:pk>/nuevo/",
        views.ReporteCreateView.as_view(),
        name="reporte_nuevo",
    ),
    path("apuntes/nuevo/", views.ApunteCreateView.as_view(), name="apunte_nuevo"),
    path("mis-apuntes/", views.MisApuntesListView.as_view(), name="mis_apuntes"),
    path(
        "apuntes/<int:pk>/editar/",
        views.ApunteUpdateView.as_view(),
        name="apunte_editar",
    ),
    path(
        "apuntes/<int:pk>/borrar/",
        views.ApunteDeleteView.as_view(),
        name="apunte_borrar",
    ),
    path(
        "apuntes/<int:apunte_pk>/comentario/nuevo/",
        views.ApunteComentarioCreateView.as_view(),
        name="apunte_comentario_nuevo",
    ),
    path(
        "apuntes/<int:apunte_pk>/comentario/<int:pk>/editar/",
        views.ApunteComentarioUpdateView.as_view(),
        name="apunte_comentario_editar",
    ),
    path(
        "apuntes/<int:apunte_pk>/comentario/<int:pk>/borrar/",
        views.ApunteComentarioDeleteView.as_view(),
        name="apunte_comentario_borrar",
    ),
    # Preview de la 1.ª pagina: publica, es lo unico del PDF que ve el anonimo.
    path(
        "apuntes/<int:pk>/preview/",
        views.ApuntePreviewView.as_view(),
        name="apunte_preview",
    ),
    # PDF completo: exige sesion. Reemplaza al link directo a /media/.
    path(
        "apuntes/<int:pk>/descargar/",
        views.ApunteArchivoView.as_view(),
        name="apunte_descargar",
    ),
    # Visor embebido del archivo principal (estilo Drive). Exige sesion.
    path(
        "apuntes/<int:pk>/visor/",
        views.ApunteArchivoVisorView.as_view(),
        name="apunte_visor",
    ),
    # Archivos adicionales de un apunte (descarga y visor). Exigen sesion.
    path(
        "archivos/<int:pk>/descargar/",
        views.ArchivoAdjuntoView.as_view(),
        name="archivo_descargar",
    ),
    path(
        "archivos/<int:pk>/visor/",
        views.ArchivoAdjuntoVisorView.as_view(),
        name="archivo_visor",
    ),
    path(
        "apuntes/<int:pk>/",
        views.ApunteDetailView.as_view(),
        name="apunte_detail",
    ),
    # Recuperacion de contrasena: el enlace se imprime en consola (ver settings).
    path(
        "recuperar/",
        auth_views.PasswordResetView.as_view(
            template_name="registration/password_reset_form.html",
            email_template_name="registration/password_reset_email.html",
            form_class=RecuperarPasswordForm,
            success_url="/recuperar/enviado/",
        ),
        name="password_reset",
    ),
    path(
        "recuperar/enviado/",
        auth_views.PasswordResetDoneView.as_view(
            template_name="registration/password_reset_done.html"
        ),
        name="password_reset_done",
    ),
    path(
        "recuperar/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="registration/password_reset_confirm.html",
            form_class=NuevaPasswordForm,
            success_url="/recuperar/completo/",
        ),
        name="password_reset_confirm",
    ),
    path(
        "recuperar/completo/",
        auth_views.PasswordResetCompleteView.as_view(
            template_name="registration/password_reset_complete.html"
        ),
        name="password_reset_complete",
    ),
]