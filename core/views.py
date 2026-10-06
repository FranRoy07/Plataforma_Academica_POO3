import csv
from io import StringIO
from pathlib import Path

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Avg, Count, OuterRef, Q
from django.http import FileResponse, Http404, HttpResponse, HttpResponseNotFound
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.views.generic import (
    CreateView,
    DeleteView,
    DetailView,
    ListView,
    TemplateView,
    UpdateView,
    View,
)

from .forms import (
    ApunteEditForm,
    ApunteForm,
    CalificacionComentarioForm,
    PerfilForm,
    RegistroForm,
)
from .models import Apunte, CalificacionComentario, Materia, Profesor
from .previews import generar_preview, preview_bytes
from .resumenes import analizar_video, titulos_importantes
from .validators import es_url_youtube
from .youtube import obtener_metadatos

PUNTOS_POR_PAGINA = 12


# El promedio NO se puede calcular con annotate(Avg("comentarios__puntuacion")):
# el join con comentarios multiplica las filas antes del LIMIT y la paginacion
# devuelve de mas o de menos. Una Subquery correlacionada no une nada, por eso.
def _subquery_calificaciones(agregado):
    return (
        CalificacionComentario.objects.filter(apunte_id=OuterRef("pk"))
        .values("apunte_id")
        .annotate(valor=agregado("puntuacion"))
        .values("valor")[:1]
    )


def _anotar_calificaciones(queryset):
    """Agrega promedio y cantidad de calificaciones sin duplicar filas."""
    return queryset.annotate(
        promedio=_subquery_calificaciones(Avg),
        cantidad_calificaciones=_subquery_calificaciones(Count),
    )


ORDENES = {
    "recientes": ["-fecha_creacion"],
    "antiguos": ["fecha_creacion"],
    "titulo": ["titulo"],
    "puntuacion": ["-promedio", "titulo"],
}


def _estrellas(puntuacion):
    """Devuelve los indices de 1 a 5 que quedan llenados.

    Se resuelve aca y no en el template porque {% if n <= promedio %} compara
    un caracter de "12345" contra un numero y nunca se cumple: las estrellas
    salian todas vacias.
    """
    return range(1, int(puntuacion or 0) + 1)


def _celda_csv(valor):
    """Escapa el CSV injection: Excel ejecuta lo que empieza con = + - @."""
    texto = "" if valor is None else str(valor)
    if texto[:1] in {"=", "+", "-", "@"}:
        try:
            float(texto)
        except ValueError:
            return "'" + texto
    return texto


class FiltrosApuntesMixin:
    """Busqueda, orden y filtros compartidos entre el listado y el CSV."""

    def get_queryset(self):
        params = self.request.GET
        queryset = Apunte.objects.select_related("materia", "usuario", "profesor")

        busqueda = params.get("q", "").strip()
        if busqueda:
            queryset = queryset.filter(
                Q(titulo__icontains=busqueda)
                | Q(materia__nombre__icontains=busqueda)
                | Q(profesor__nombre__icontains=busqueda)
                | Q(profesor__apellido__icontains=busqueda)
            )

        profesor = params.get("profesor", "").strip()
        if profesor.isdigit():
            queryset = queryset.filter(profesor_id=int(profesor))

        anio = params.get("anio", "").strip()
        if anio.isdigit() and int(anio) in dict(Materia.ANIOS):
            queryset = queryset.filter(materia__anio=int(anio))

        if params.get("con_video") == "1":
            queryset = queryset.exclude(url_youtube__isnull=True).exclude(url_youtube="")

        queryset = _anotar_calificaciones(queryset)

        return queryset.order_by(*ORDENES[self.orden_activo()])

    def orden_activo(self):
        """Normaliza el parametro de orden: lo que no esta en ORDENES se descarta."""
        orden = self.request.GET.get("orden", "recientes").strip()
        return orden if orden in ORDENES else "recientes"

    def get_contexto_filtros(self):
        return {
            "busqueda": self.request.GET.get("q", "").strip(),
            "orden": self.orden_activo(),
            "profesor_seleccionado": self.request.GET.get("profesor", ""),
            "con_video": self.request.GET.get("con_video") == "1",
            "anio_seleccionado": self.anio_activo(),
            "anios": Materia.ANIOS,
            "profesores": Profesor.objects.all(),
        }

    def anio_activo(self):
        """Normaliza el parametro de anio: lo que no es un año valido se descarta."""
        anio = self.request.GET.get("anio", "").strip()
        return int(anio) if anio.isdigit() and int(anio) in dict(Materia.ANIOS) else None


class ApunteListView(FiltrosApuntesMixin, ListView):
    """Listado de apuntes con busqueda, orden, filtros y paginacion."""

    model = Apunte
    template_name = "home.html"
    context_object_name = "apuntes"
    paginate_by = PUNTOS_POR_PAGINA

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(self.get_contexto_filtros())
        return context


class ApunteCsvView(FiltrosApuntesMixin, ListView):
    """Exporta el listado ya filtrado a CSV. Respeta los mismos filtros.

    Hereda de ListView solo para reutilizar el mixin de filtros, pero escribe la
    respuesta a mano: get() no renderiza template ni pagina.

    No lleva LoginRequiredMixin a proposito: el listado es publico y el CSV sale
    de la misma queryset. Si se exigiera sesion, el boton "Exportar CSV" fallaria
    justo para los anonimos que si ven los apuntes.
    """

    model = Apunte
    context_object_name = "apuntes"
    paginate_by = None

    ENCABEZADOS = [
        "Titulo",
        "Materia",
        "Codigo",
        "Profesor",
        "Autor",
        "Publicado",
        "Puntaje promedio",
        "Calificaciones",
        "Video",
    ]

    def get(self, request, *args, **kwargs):
        filas = [list(self.ENCABEZADOS)]
        for apunte in self.get_queryset():
            filas.append(
                [
                    _celda_csv(valor)
                    for valor in (
                        apunte.titulo,
                        apunte.materia.nombre,
                        apunte.materia.codigo,
                        apunte.profesor or "",
                        apunte.usuario.username,
                        apunte.fecha_creacion.strftime("%Y-%m-%d %H:%M"),
                        f"{apunte.promedio:.2f}" if apunte.promedio is not None else "",
                        apunte.cantidad_calificaciones or "",
                        apunte.url_youtube or "",
                    )
                ]
            )

        buffer = StringIO()
        csv.writer(buffer).writerows(filas)

        respuesta = HttpResponse(
            buffer.getvalue(), content_type="text/csv; charset=utf-8-sig"
        )
        respuesta["Content-Disposition"] = 'attachment; filename="apuntes.csv"'
        return respuesta


class EsAutorMixin(UserPassesTestMixin):
    """Permite operar solo sobre los apuntes del usuario en sesion."""

    def get_test_func(self):
        # UserPassesTestMixin busca un metodo llamado test_<NombreDeLaClaSE>, asi
        # que test_es_autor nunca se encuentra solo y get_test_func terminaba
        # levantando NotImplementedError. Hay que devolverlo a mano.
        return self.test_es_autor

    def test_es_autor(self):
        return self.get_object().usuario_id == self.request.user.id

    def handle_no_permission(self):
        # Si el usuario esta autenticado y no es el autor, es un 403 de verdad:
        # un 404 lo haria pensar que el apunte no existe.
        if self.request.user.is_authenticated:
            raise PermissionDenied("Solo el autor puede modificar este apunte.")
        return super().handle_no_permission()


class RegistroView(CreateView):
    """Alta de usuario: crea la cuenta y abre sesion en el mismo paso."""

    form_class = RegistroForm
    template_name = "registro.html"
    success_url = reverse_lazy("home")

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("home")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        response = super().form_valid(form)
        login(self.request, self.object)
        messages.success(self.request, f"¡Bienvenido, {self.object.username}!")
        return response


class ApunteCreateView(LoginRequiredMixin, CreateView):
    """Publicacion de un apunte. El autor siempre es el usuario en sesion."""

    model = Apunte
    form_class = ApunteForm
    template_name = "apunte_form.html"

    def form_valid(self, form):
        form.instance.usuario = self.request.user
        response = super().form_valid(form)
        # La preview y los metadatos del video se generan despues de guardar:
        # generar_preview necesita el archivo en disco y el pk ya asignado.
        self._completar_metadatos(self.object)
        messages.success(self.request, "Tu apunte se publico correctamente.")
        return response

    def _completar_metadatos(self, apunte):
        """Genera la preview del PDF y trae titulo/canal del video.

        Todo el rodeo es blando: si falla, el apunte se publico igual y el autor
        puede reintentar con `manage.py generar_previews`.
        """
        cambios = []

        if generar_preview(apunte):
            cambios.append("preview_pdf")

        if es_url_youtube(apunte.url_youtube):
            datos = obtener_metadatos(apunte.url_youtube)
            if datos:
                apunte.titulo_video = datos["titulo"]
                apunte.canal_video = datos["canal"]
                cambios += ["titulo_video", "canal_video"]

        if cambios:
            apunte.save(update_fields=cambios)


class ApunteDetailView(DetailView):
    model = Apunte
    template_name = "apunte_detail.html"
    context_object_name = "apunte"

    def get_queryset(self):
        # Los comentarios son publicos: el gating protege el PDF, no la opinion.
        return Apunte.objects.select_related("materia", "profesor", "usuario")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        apunte = context["apunte"]
        calificaciones = list(
            CalificacionComentario.objects.filter(apunte=apunte)
            .select_related("usuario")
            .order_by("-fecha")
        )
        context["comentarios"] = calificaciones
        # El template del formulario de calificacion lo usa para el titulo y el
        # boton de cancelar, asi no depende de view.kwargs.
        context["apunte"] = apunte
        # El split se hace en la vista: en el template no se pueden pasar
        # argumentos con comillas a un filtro.
        context["palabras_clave_lista"] = [
            clave.strip()
            for clave in (apunte.palabras_clave or "").split(",")
            if clave.strip()
        ]
        # Los titulos del video se recalculan del titulo guardado por oEmbed, en
        # vez de releerlos del resumen: asi el autor ve lo mismo que el anonimo.
        context["titulos_importantes_lista"] = titulos_importantes(apunte.titulo_video)
        context["promedio"] = (
            round(sum(c.puntuacion for c in calificaciones) / len(calificaciones), 1)
            if calificaciones
            else None
        )
        # Las estrellas se arman en la vista: en el template no se puede comparar
        # un caracter de "12345" con un numero, {% if n <= promedio %} nunca entra.
        context["estrellas_promedio"] = _estrellas(context["promedio"])
        for calificacion in calificaciones:
            calificacion.estrellas = _estrellas(calificacion.puntuacion)
        context["es_autor"] = apunte.usuario_id == self.request.user.id
        context["ya_califico"] = self.request.user.is_authenticated and any(
            c.usuario_id == self.request.user.id for c in calificaciones
        )
        return context


class PerfilView(LoginRequiredMixin, TemplateView):
    template_name = "perfil.html"


class ApunteResumenView(LoginRequiredMixin, EsAutorMixin, View):
    """Genera palabras clave, titulos importantes y resumen, sin IA externa.

    El resumen es del VIDEO: combina el titulo que trae oEmbed con la
    descripcion del autor (ver core.youtube y core.resumenes). Si el apunte no
    tiene video, analiza solo la descripcion.
    """

    http_method_names = ["post"]

    def get_object(self):
        return get_object_or_404(Apunte, pk=self.kwargs["pk"])

    def post(self, request, pk):
        apunte = self.get_object()

        # Si el apunte tiene video y nunca se trajo su titulo, se pide ahora:
        # el autor puede haber pegado el link antes de que existiera oEmbed.
        if es_url_youtube(apunte.url_youtube) and not apunte.titulo_video:
            datos = obtener_metadatos(apunte.url_youtube)
            if datos:
                apunte.titulo_video = datos["titulo"]
                apunte.canal_video = datos["canal"]
                apunte.save(update_fields=["titulo_video", "canal_video"])

        analisis = analizar_video(apunte.titulo_video, apunte.descripcion)

        apunte.palabras_clave = analisis["palabras_clave"]
        apunte.resumen_ia = analisis["resumen"]
        apunte.save(update_fields=["palabras_clave", "resumen_ia"])

        if not analisis["resumen"]:
            messages.warning(
                request,
                "La descripción es muy corta para generar un resumen. "
                "Agregá más detalle al apunte e intentá de nuevo.",
            )
        elif apunte.titulo_video:
            messages.success(
                request, "Se generó el resumen del video y las palabras clave."
            )
        else:
            messages.success(
                request,
                "Se generó el resumen y las palabras clave. "
                "Si querés que sea del video, agregale un link de YouTube.",
            )
        return redirect(apunte.get_absolute_url())


class ApuntePreviewView(DetailView):
    """Sirve la imagen de la primera pagina del PDF. Publico a proposito.

    Es la unica parte del archivo que ve un anonimo, y por eso devuelve bytes,
    no la URL del PDF: asi el bloqueo del archivo completo no depende de que
    /media/ este o no servido por el servidor web.
    """

    model = Apunte
    http_method_names = ["get"]

    def get(self, request, *args, **kwargs):
        apunte = self.get_object()
        contenido = preview_bytes(apunte)
        if not contenido:
            return HttpResponseNotFound("Este apunte todavia no tiene vista previa.")
        respuesta = HttpResponse(contenido, content_type="image/png")
        # El nombre del archivo evita que el navegador la Puedes recargar de mas.
        respuesta["Content-Disposition"] = 'inline; filename="preview.png"'
        return respuesta


class ApunteArchivoView(LoginRequiredMixin, DetailView):
    """Descarga el PDF completo. Requiere sesion: es el gating real del archivo.

    Sirve con FileResponse y no con un link a /media/, para que el PDF no quede
    accesible por URL directa y el bloqueo no dependa del servidor web.
    """

    model = Apunte
    http_method_names = ["get"]

    def get(self, request, *args, **kwargs):
        apunte = self.get_object()
        if not apunte.archivo:
            raise Http404("Este apunte no tiene archivo adjunto.")
        nombre = Path(apunte.archivo.name).name
        return FileResponse(
            apunte.archivo.open("rb"),
            as_attachment=True,
            filename=nombre,
            content_type="application/pdf",
        )


class ApunteUpdateView(LoginRequiredMixin, EsAutorMixin, UpdateView):
    """Corrige un apunte propio. La fecha de publicacion no se modifica."""

    model = Apunte
    form_class = ApunteEditForm
    template_name = "apunte_form.html"

    def form_valid(self, form):
        # Si el autor no subio un PDF nuevo, se conserva el que ya tenia:
        # el campo llega vacio y guardarlo asi dejaria el apunte sin archivo.
        archivo_nuevo = bool(form.cleaned_data.get("archivo"))
        if not archivo_nuevo:
            form.instance.archivo = self.object.archivo
        response = super().form_valid(form)
        if archivo_nuevo:
            # La preview es de una pagina concreta: si cambia el PDF hay que
            # volver a renderizar, si no el anonimo veria la anterior.
            if generar_preview(self.object):
                self.object.save(update_fields=["preview_pdf"])
        messages.success(self.request, "Tu apunte se actualizó correctamente.")
        return response


class ApunteDeleteView(LoginRequiredMixin, EsAutorMixin, DeleteView):
    """Elimina un apunte propio, previa confirmacion."""

    model = Apunte
    template_name = "apunte_confirm_delete.html"
    success_url = reverse_lazy("home")

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "El apunte se eliminó correctamente.")
        return response


class ApunteComentarioCreateView(LoginRequiredMixin, CreateView):
    """Califica y comenta un apunte. Un comentario por usuario y apunte."""

    model = CalificacionComentario
    form_class = CalificacionComentarioForm
    template_name = "apunte_comentario_form.html"

    def get_apunte(self):
        return get_object_or_404(Apunte, pk=self.kwargs["apunte_pk"])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["apunte"] = self.get_apunte()
        return context

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["apunte"] = self.get_apunte()
        kwargs["usuario"] = self.request.user
        return kwargs

    def form_valid(self, form):
        form.instance.apunte = self.get_apunte()
        form.instance.usuario = self.request.user
        response = super().form_valid(form)
        messages.success(self.request, "¡Gracias por calificar este apunte!")
        return redirect(f"{form.instance.apunte.get_absolute_url()}#comentarios")

    def get_success_url(self):
        # El redirect real lo hace form_valid, con el ancla a la seccion.
        return reverse("apunte_detail", kwargs={"pk": self.kwargs["apunte_pk"]})


class PerfilEditView(LoginRequiredMixin, UpdateView):
    """Actualiza los datos del perfil del usuario en sesion."""

    form_class = PerfilForm
    template_name = "perfil_editar.html"
    success_url = reverse_lazy("perfil")

    def get_object(self, queryset=None):
        return self.request.user

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Tus datos se actualizaron correctamente.")
        return response