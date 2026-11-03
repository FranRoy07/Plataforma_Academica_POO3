import logging
import mimetypes
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.storage import default_storage
from django.core.paginator import Paginator
from django.db import DatabaseError, connection
from django.db.models import Avg, Count, F, OuterRef, Prefetch, Q
from django.forms import modelformset_factory
from django.forms.models import BaseModelFormSet
from django.http import (
    FileResponse,
    Http404,
    HttpResponse,
    HttpResponseNotFound,
    JsonResponse,
)
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.clickjacking import (
    xframe_options_exempt,
    xframe_options_sameorigin,
)
from django.views.generic import (
    CreateView,
    DeleteView,
    DetailView,
    ListView,
    TemplateView,
    UpdateView,
    View,
)

from .busqueda_academica import buscar as buscar_academico
from .forms import (
    ApunteEditForm,
    ApunteForm,
    ArchivoApunteForm,
    CalificacionComentarioForm,
    ColeccionForm,
    PerfilForm,
    RegistroForm,
    ReporteForm,
)
from .models import (
    Apunte,
    ArchivoApunte,
    CalificacionComentario,
    CARRERA_LICENCIATURA,
    Carrera,
    Coleccion,
    Materia,
    Reporte,
    UsuarioCustom,
)
from .previews import generar_preview, preview_bytes

logger = logging.getLogger(__name__)
from .validators import es_url_youtube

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


TIPOS_MEDIA = {
    "mp3": "audio/mpeg",
    "mp4": "video/mp4",
    "webm": "video/webm",
}


def _contenido_para_tipo(ruta):
    """Tipo MIME de un archivo por su extension; binario si no se reconoce.

    Las grabaciones van por tabla y no por ``mimetypes``: en Windows ese modulo
    consulta el registro y puede devolver ``None`` para ``.webm``, con lo que el
    navegador no reproduciria el archivo en el visor.
    """
    extension = Path(ruta).suffix.lower().lstrip(".")
    if extension in TIPOS_MEDIA:
        return TIPOS_MEDIA[extension]
    tipo, _ = mimetypes.guess_type(ruta)
    return tipo or "application/octet-stream"


def _apuntes_visibles(queryset, user):
    """Recorta el queryset a lo que el usuario puede ver.

    Los publicos los ve cualquiera; los privados solo el autor y el staff.
    """
    if user.is_staff:
        return queryset
    if user.is_authenticated:
        return queryset.filter(Q(es_publico=True) | Q(usuario=user))
    return queryset.filter(es_publico=True)


class FiltrosApuntesMixin:
    """Busqueda, orden y filtros compartidos por el listado."""

    def get_queryset(self):
        params = self.request.GET
        queryset = _apuntes_visibles(
            Apunte.objects.select_related("materia", "usuario", "carrera")
            .prefetch_related("materia__carreras_en__carrera"),
            self.request.user,
        )

        busqueda = params.get("q", "").strip()
        if busqueda:
            queryset = queryset.filter(
                Q(titulo__icontains=busqueda)
                | Q(descripcion__icontains=busqueda)
                | Q(materia__nombre__icontains=busqueda)
                | Q(usuario__username__icontains=busqueda)
                | Q(usuario__first_name__icontains=busqueda)
                | Q(usuario__last_name__icontains=busqueda)
            )

        materia = params.get("materia", "").strip()
        if materia.isdigit() and Materia.objects.filter(pk=materia).exists():
            queryset = queryset.filter(materia_id=int(materia))

        carrera = params.get("carrera", "").strip()
        carrera_sel = None
        if carrera.isdigit() and Carrera.objects.filter(pk=carrera).exists():
            carrera_sel = Carrera.objects.get(pk=carrera)
            queryset = queryset.filter(carrera=carrera_sel)

        anio = params.get("anio", "").strip()
        if anio.isdigit() and int(anio) in dict(Materia.ANIOS):
            anio = int(anio)
            # El año de un apunte sale del enlace (materia, carrera del apunte).
            # Si el apunte no tiene carrera, se cae al año de referencia de la
            # materia (el de la Licenciatura). El filtro respeta esa logica.
            if carrera_sel:
                queryset = queryset.filter(
                    materia__carreras_en__carrera=carrera_sel,
                    materia__carreras_en__anio=anio,
                )
            else:
                queryset = queryset.filter(
                    Q(
                        carrera__isnull=False,
                        materia__carreras_en__carrera=F("carrera"),
                        materia__carreras_en__anio=anio,
                    )
                    | Q(
                        carrera__isnull=True,
                        materia__carreras_en__carrera__nombre=CARRERA_LICENCIATURA,
                        materia__carreras_en__anio=anio,
                    )
                ).distinct()

        if params.get("con_video") == "1":
            queryset = queryset.exclude(url_youtube__isnull=True).exclude(url_youtube="")

        if params.get("privado") == "1":
            queryset = queryset.filter(es_publico=False)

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
            "con_video": self.request.GET.get("con_video") == "1",
            "privado": self.request.GET.get("privado") == "1",
            "materia_seleccionada": self.request.GET.get("materia", ""),
            "carrera_seleccionada": self.request.GET.get("carrera", ""),
            "anio_seleccionado": self.request.GET.get("anio", ""),
            "materias_por_anio": self._materias_por_anio(),
            "carreras": Carrera.objects.all(),
            "anios": Materia.ANIOS,
            "hay_filtros": any(
                self.request.GET.get(clave)
                for clave in ("q", "materia", "carrera", "anio", "con_video", "privado")
            ),
        }

    def _materias_por_anio(self):
        """Agrupa las materias por año de referencia para el select de filtros.

        La materia ya no tiene un año propio: se agrupa por ``anio_referencia``
        (el de la Licenciatura, o el menor si no pertenece a esa carrera).
        """
        etiqueta_anio = dict(Materia.ANIOS)
        grupos = {}
        for materia in Materia.objects.all().prefetch_related("carreras_en__carrera"):
            grupos.setdefault(materia.anio_referencia, []).append(materia)
        return [
            (anio, etiqueta_anio.get(anio, "Sin año"), materias)
            for anio, materias in sorted(
                grupos.items(), key=lambda par: (par[0] is None, par[0])
            )
        ]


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


class MisApuntesListView(LoginRequiredMixin, FiltrosApuntesMixin, ListView):
    """Listado de apuntes del usuario autenticado con filtros completos."""

    model = Apunte
    template_name = "mis_apuntes.html"
    context_object_name = "apuntes"
    paginate_by = PUNTOS_POR_PAGINA

    def get_queryset(self):
        return super().get_queryset().filter(usuario=self.request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(self.get_contexto_filtros())
        context["es_mis_apuntes"] = True
        context["tiene_apuntes"] = Apunte.objects.filter(usuario=self.request.user).exists()
        return context


class BuscarAcademicoView(View):
    """Busqueda bibliografica externa (OpenAlex y CORE) en JSON. Publica.

    No toca la base local: delega en core.busqueda_academica y devuelve los
    resultados normalizados. Todo fallo externo es blando (ver ese modulo).
    """

    http_method_names = ["get"]

    def get(self, request, *args, **kwargs):
        termino = request.GET.get("q", "").strip()
        if not termino:
            return JsonResponse({"resultados": []})
        return JsonResponse({"resultados": buscar_academico(termino)})


class HealthzView(View):
    """Comprueba que la app y la base de datos respondan.

    Lo usa Render para el health check y cron-job.org para mantener el servicio
    despierto. No toca datos ni requiere sesion.
    """

    http_method_names = ["get", "head"]

    def get(self, request, *args, **kwargs):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
        except DatabaseError:
            return HttpResponse(
                "error", status=503, content_type="text/plain; charset=utf-8"
            )
        return HttpResponse(status=204)


class ServiceWorkerView(View):
    """Sirve el service worker desde la raiz para que controle todo el sitio.

    Un SW registrado en /static/js/sw.js solo controla /static/js/; las
    navegaciones de la app quedaban fuera de su scope. Servirlo en /sw.js y
    mandar Service-Worker-Allowed: / resuelve el problema sin depender del
    servidor web ni de copiar el archivo a la raiz.
    """

    http_method_names = ["get"]

    def get(self, request, *args, **kwargs):
        ruta = Path(settings.BASE_DIR) / "static" / "js" / "sw.js"
        if not ruta.is_file():
            raise Http404("El service worker no esta disponible.")
        respuesta = HttpResponse(
            ruta.read_bytes(), content_type="application/javascript"
        )
        respuesta["Service-Worker-Allowed"] = "/"
        respuesta["Cache-Control"] = "no-cache"
        return respuesta


class EsAutorMixin(UserPassesTestMixin):
    """Permite operar solo sobre los apuntes del usuario en sesion."""

    def get_test_func(self):
        # UserPassesTestMixin busca un metodo llamado test_<NombreDeLaClaSE>, asi
        # que test_es_autor nunca se encuentra solo y get_test_func terminaba
        # levantando NotImplementedError. Hay que devolverlo a mano.
        return self.test_es_autor

    def test_es_autor(self):
        obj = self.get_object()
        return obj.usuario_id == self.request.user.id or self.request.user.is_staff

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


MAX_ARCHIVOS_ADICIONALES = 4


class ArchivoAdjuntoFormSet(BaseModelFormSet):
    """Formset de adjuntos con un tope real de archivos.

    ``validate_max`` no sirve aca: cuenta tambien las filas marcadas DELETE, asi
    que borrar un adjunto e intentar subir otro en la misma edicion fallaria
    aunque el total final no supere el maximo. Este clean cuenta solo los
    archivos que quedan (los que ya existen y los nuevos con archivo).
    """

    def full_clean(self):
        # BootstrapFormMixin consulta self.errors dentro del __init__ de cada
        # form y eso dispara full_clean() ANTES de que el formset agregue el
        # campo DELETE. El form queda cacheado como valido sin ese campo y
        # marcar "borrar" no hace nada. Se invalida la cache para que la
        # validacion real corra ya con DELETE presente.
        for form in self.forms:
            form._errors = None
        super().full_clean()

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        total = 0
        for form in self.forms:
            if not getattr(form, "cleaned_data", None):
                continue
            if form.cleaned_data.get("DELETE"):
                continue
            if form.instance.pk or form.cleaned_data.get("archivo"):
                total += 1
        if total > MAX_ARCHIVOS_ADICIONALES:
            raise ValidationError(
                "Podes adjuntar hasta %(maximo)d archivos adicionales "
                "(%(total)d en total contando el archivo principal)."
                % {
                    "maximo": MAX_ARCHIVOS_ADICIONALES,
                    "total": MAX_ARCHIVOS_ADICIONALES + 1,
                }
            )


ArchivoFormSet = modelformset_factory(
    ArchivoApunte,
    form=ArchivoApunteForm,
    formset=ArchivoAdjuntoFormSet,
    extra=1,
    max_num=MAX_ARCHIVOS_ADICIONALES,
    can_delete=True,
)


class ConArchivosFormSetMixin:
    """Maneja la formset de archivos adicionales junto al form del apunte.

    Si el POST no trae el ManagementForm (formularios viejos o tests que postean
    solo los campos del apunte) la formset se ignora en vez de reventar.
    """

    _formset_prefix = "archivos"

    def _queryset_formset(self):
        apunte = getattr(self, "object", None)
        if apunte is None:
            return ArchivoApunte.objects.none()
        return ArchivoApunte.objects.filter(apunte=apunte)

    def _formset(self):
        if self.request.method == "POST":
            return ArchivoFormSet(
                self.request.POST,
                self.request.FILES,
                prefix=self._formset_prefix,
                queryset=self._queryset_formset(),
            )
        return ArchivoFormSet(
            prefix=self._formset_prefix, queryset=self._queryset_formset()
        )

    def _hay_formset_en_post(self):
        return f"{self._formset_prefix}-TOTAL_FORMS" in self.request.POST

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["archivo_formset"] = kwargs.get("archivo_formset") or self._formset()
        return context

    def _formset_valido(self):
        """Valida la formset del POST y la deja lista para guardar.

        Se llama desde ``form_valid`` (no desde ``post``) porque en el UpdateView
        ``self.object`` todavia no existe cuando corre el post del mixin, y el
        queryset de adjuntos saldria vacio.
        """
        if not self._hay_formset_en_post():
            self._archivo_formset = None
            return True
        self._archivo_formset = ArchivoFormSet(
            self.request.POST,
            self.request.FILES,
            prefix=self._formset_prefix,
            queryset=self._queryset_formset(),
        )
        return self._archivo_formset.is_valid()

    def _guardar_archivos(self, apunte):
        formset = getattr(self, "_archivo_formset", None)
        if formset is None:
            return
        instancias = formset.save(commit=False)
        for borrado in formset.deleted_objects:
            borrado.delete()
        for indice, archivo in enumerate(instancias):
            archivo.apunte = apunte
            archivo.orden = indice
            archivo.save()

    def form_invalid(self, form):
        formset = getattr(self, "_archivo_formset", None)
        return self.render_to_response(
            self.get_context_data(
                form=form, archivo_formset=formset or self._formset()
            )
        )


class ApunteCreateView(LoginRequiredMixin, ConArchivosFormSetMixin, CreateView):
    """Publicacion de un apunte. El autor siempre es el usuario en sesion."""

    model = Apunte
    form_class = ApunteForm
    template_name = "apunte_form.html"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        # Solo se ofrecen (y se guardan) las colecciones del usuario en sesion.
        kwargs["usuario"] = self.request.user
        return kwargs

    def _coleccion_destino(self):
        """La coleccion propia indicada en ?coleccion=<pk>, si existe."""
        pk = self.request.GET.get("coleccion")
        if not pk:
            return None
        return Coleccion.objects.filter(pk=pk, usuario=self.request.user).first()

    def get_initial(self):
        initial = super().get_initial()
        # Al subir desde una coleccion (?coleccion=<pk>) se marca sola.
        coleccion = self._coleccion_destino()
        if coleccion is not None:
            initial["colecciones"] = [coleccion.pk]
        return initial

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["coleccion_destino"] = self._coleccion_destino()
        return context

    def get_success_url(self):
        # ?next= permite volver a la coleccion desde la que se subio. Solo se
        # aceptan destinos del propio sitio (evita open redirect).
        destino = self.request.POST.get("next") or self.request.GET.get("next")
        if destino and url_has_allowed_host_and_scheme(
            destino,
            allowed_hosts={self.request.get_host()},
            require_https=self.request.is_secure(),
        ):
            return destino
        return super().get_success_url()

    def form_valid(self, form):
        if not self._formset_valido():
            return self.form_invalid(form)
        form.instance.usuario = self.request.user
        response = super().form_valid(form)
        self._guardar_archivos(self.object)
        # El M2M corre despues del save: el apunte ya tiene pk.
        colecciones = form.cleaned_data.get("colecciones")
        if colecciones:
            self.object.colecciones.add(*colecciones)
        # Generar preview del archivo después de guardar (necesita pk y archivo en disco).
        if generar_preview(self.object):
            self.object.save(update_fields=["preview_pdf"])
        messages.success(self.request, "Tu apunte se publico correctamente.")
        return response


class ApunteDetailView(DetailView):
    model = Apunte
    template_name = "apunte_detail.html"
    context_object_name = "apunte"

    def get_queryset(self):
        # Los comentarios son publicos: el gating protege el PDF, no la opinion.
        # Un apunte privado de un tercero se comporta como inexistente (404).
        return _apuntes_visibles(
            Apunte.objects.select_related("materia", "carrera", "usuario").prefetch_related(
                "archivos_adicionales", "materia__carreras_en__carrera"
            ),
            self.request.user,
        )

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
        context["promedio"] = (
            round(sum(c.puntuacion for c in calificaciones) / len(calificaciones), 1)
            if calificaciones
            else None
        )
        # Las estrellas se arman en la vista: en el template no se puede comparar
        # un caracter de "12345" con un numero, {% if n <= promedio %} nunca entra.
        context["estrellas_promedio"] = _estrellas(context["promedio"])
        # El template itera indices enteros: comparar contra los caracteres de
        # "12345" nunca daba True y todas las estrellas salian vacias.
        context["estrellas_rango"] = range(1, 6)
        for calificacion in calificaciones:
            calificacion.estrellas = _estrellas(calificacion.puntuacion)
        context["es_autor"] = (
            self.request.user.is_authenticated
            and apunte.usuario_id == self.request.user.id
        )
        context["puede_editar_apunte"] = context["es_autor"] or (
            self.request.user.is_authenticated and self.request.user.is_staff
        )
        context["ya_califico"] = self.request.user.is_authenticated and any(
            c.usuario_id == self.request.user.id for c in calificaciones
        )
        context["archivos_adicionales"] = apunte.archivos_adicionales.all()
        # Colecciones del propio usuario que ya contienen este apunte, para
        # poder agregarlo/quitar de una sin salir del detalle.
        if self.request.user.is_authenticated:
            context["mis_colecciones"] = (
                Coleccion.objects.filter(usuario=self.request.user)
                .annotate(
                    ya_lo_tiene=Count(
                        "apuntes", filter=Q(apuntes__pk=apunte.pk)
                    )
                )
                .order_by("-fecha_creacion")
            )
        return context


class PerfilView(LoginRequiredMixin, TemplateView):
    template_name = "perfil.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        apuntes = self.request.user.apuntes_publicados.select_related(
            "materia", "carrera"
        ).prefetch_related("materia__carreras_en__carrera").order_by(
            "-fecha_creacion"
        )
        context["total_apuntes"] = apuntes.count()
        context["total_privados"] = apuntes.filter(es_publico=False).count()
        context["apuntes"] = Paginator(apuntes, PUNTOS_POR_PAGINA).get_page(
            self.request.GET.get("page")
        )
        return context


@method_decorator(xframe_options_exempt, name="dispatch")
@method_decorator(xframe_options_exempt, name="dispatch")
class ApuntePreviewView(DetailView):
    """Sirve la imagen de la primera pagina del PDF. Publico a proposito.

    Es la unica parte del archivo que ve un anonimo, y por eso devuelve bytes,
    no la URL del PDF: asi el bloqueo del archivo completo no depende de que
    /media/ este o no servido por el servidor web.
    """

    model = Apunte
    http_method_names = ["get"]

    def get_queryset(self):
        return _apuntes_visibles(Apunte.objects.all(), self.request.user)

    def get(self, request, *args, **kwargs):
        apunte = self.get_object()
        contenido = preview_bytes(apunte)
        if not contenido:
            return HttpResponseNotFound("Este apunte todavia no tiene vista previa.")
        respuesta = HttpResponse(contenido, content_type="image/png")
        # El nombre del archivo evita que el navegador la vuelva a recargar de mas.
        respuesta["Content-Disposition"] = 'inline; filename="preview.png"'
        respuesta["X-Frame-Options"] = "SAMEORIGIN"
        return respuesta


def _servir_archivo(campo_archivo, inline=False):
    """Devuelve un FileResponse para un FieldFile cualquiera.

    El archivo se sirve siempre como bytes desde la vista (no por /media/): asi
    el bloqueo por sesion no depende de como el servidor web expone MEDIA_ROOT.
    """
    nombre = Path(campo_archivo.name).name
    try:
        archivo = campo_archivo.open("rb")
    except Exception as error:  # noqa: BLE001 - storage local o remoto
        logger.warning("No se pudo abrir %s: %s", nombre, error)
        raise Http404("El archivo ya no esta disponible.")
    # FileResponse arma el Content-Disposition con RFC 5987 cuando el nombre
    # tiene acentos. Pasarlo a mano en headers lo duplicaba y rompia esos casos.
    return FileResponse(
        archivo,
        as_attachment=not inline,
        filename=nombre,
        content_type=_contenido_para_tipo(nombre),
    )


class ApunteArchivoView(LoginRequiredMixin, DetailView):
    """Descarga el archivo principal. Requiere sesion: es el gating real.

    Sirve con FileResponse y no con un link a /media/, para que el archivo no
    quede accesible por URL directa y el bloqueo no dependa del servidor web.
    """

    model = Apunte
    http_method_names = ["get"]

    def get_queryset(self):
        return _apuntes_visibles(Apunte.objects.all(), self.request.user)

    def get(self, request, *args, **kwargs):
        apunte = self.get_object()
        if not apunte.archivo:
            raise Http404("Este apunte no tiene archivo adjunto.")
        return _servir_archivo(apunte.archivo)


@method_decorator(xframe_options_sameorigin, name="dispatch")
class ApunteArchivoVisorView(LoginRequiredMixin, DetailView):
    """Muestra el archivo principal embebido (estilo Drive). Solo con sesion."""

    model = Apunte
    http_method_names = ["get"]

    def get_queryset(self):
        return _apuntes_visibles(Apunte.objects.all(), self.request.user)

    def get(self, request, *args, **kwargs):
        apunte = self.get_object()
        if not apunte.archivo:
            raise Http404("Este apunte no tiene archivo adjunto.")
        return _servir_archivo(apunte.archivo, inline=True)


class ArchivoAdjuntoView(LoginRequiredMixin, DetailView):
    """Descarga de un archivo adicional de un apunte."""

    model = ArchivoApunte
    http_method_names = ["get"]

    def get_queryset(self):
        # La visibilidad la define el apunte: un adjunto de un apunte privado
        # ajeno se comporta como inexistente.
        return ArchivoApunte.objects.select_related("apunte").filter(
            apunte__in=_apuntes_visibles(Apunte.objects.all(), self.request.user)
        )

    def get(self, request, *args, **kwargs):
        archivo = self.get_object()
        if not archivo.archivo:
            raise Http404("Este archivo ya no esta disponible.")
        return _servir_archivo(archivo.archivo)


@method_decorator(xframe_options_sameorigin, name="dispatch")
class ArchivoAdjuntoVisorView(LoginRequiredMixin, DetailView):
    """Muestra un archivo adicional embebido (estilo Drive)."""

    model = ArchivoApunte
    http_method_names = ["get"]

    def get_queryset(self):
        return ArchivoApunte.objects.select_related("apunte").filter(
            apunte__in=_apuntes_visibles(Apunte.objects.all(), self.request.user)
        )

    def get(self, request, *args, **kwargs):
        archivo = self.get_object()
        if not archivo.archivo:
            raise Http404("Este archivo ya no esta disponible.")
        return _servir_archivo(archivo.archivo, inline=True)


class ApunteUpdateView(LoginRequiredMixin, EsAutorMixin, ConArchivosFormSetMixin, UpdateView):
    """Corrige un apunte propio. La fecha de publicacion no se modifica."""

    model = Apunte
    form_class = ApunteEditForm
    template_name = "apunte_form.html"

    def form_valid(self, form):
        if not self._formset_valido():
            return self.form_invalid(form)
        # Si el autor no subio un PDF nuevo, se conserva el que ya tenia:
        # el campo llega vacio y guardarlo asi dejaria el apunte sin archivo.
        archivo_nuevo = bool(form.cleaned_data.get("archivo"))
        if not archivo_nuevo:
            form.instance.archivo = self.object.archivo
        response = super().form_valid(form)
        self._guardar_archivos(self.object)
        if archivo_nuevo:
            # La preview es de una pagina concreta: si cambia el PDF hay que
            # volver a renderizar. Si el formato nuevo no admite miniatura,
            # generar_preview() limpia preview_pdf y hay que persistir eso.
            generada = generar_preview(self.object)
            if generada or not self.object.preview_pdf:
                self.object.save(update_fields=["preview_pdf"])
        messages.success(self.request, "Tu apunte se actualizó correctamente.")
        return response

    def get_success_url(self):
        return reverse("mis_apuntes")


class ApunteDeleteView(LoginRequiredMixin, EsAutorMixin, DeleteView):
    """Elimina un apunte propio, previa confirmacion."""

    model = Apunte
    template_name = "apunte_confirm_delete.html"
    success_url = reverse_lazy("mis_apuntes")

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
        return get_object_or_404(
            _apuntes_visibles(Apunte.objects.all(), self.request.user),
            pk=self.kwargs["apunte_pk"],
        )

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


class ApunteComentarioUpdateView(LoginRequiredMixin, UpdateView):
    """Edita el comentario y la puntuacion del propio usuario.

    El filtro por usuario hace que un tercero reciba 404: no se revela si el
    comentario existe. Staff tampoco tiene permiso especial sobre comentarios
    ajenos; la moderacion se hace desde el admin.
    """

    model = CalificacionComentario
    form_class = CalificacionComentarioForm
    template_name = "apunte_comentario_form.html"

    def get_queryset(self):
        return CalificacionComentario.objects.filter(
            usuario=self.request.user,
            apunte_id=self.kwargs["apunte_pk"],
        ).select_related("apunte")

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["apunte"] = self.object.apunte
        kwargs["usuario"] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["apunte"] = self.object.apunte
        context["editando"] = True
        return context

    def form_valid(self, form):
        if form.has_changed():
            form.instance.fecha_edicion = timezone.now()
        response = super().form_valid(form)
        messages.success(self.request, "Tu comentario se actualizo correctamente.")
        return response

    def get_success_url(self):
        return (
            reverse("apunte_detail", kwargs={"pk": self.object.apunte_id})
            + "#comentarios"
        )


class ApunteComentarioDeleteView(LoginRequiredMixin, DeleteView):
    """Borra definitivamente un comentario propio, solo por POST."""

    model = CalificacionComentario
    http_method_names = ["post"]

    def get_queryset(self):
        return CalificacionComentario.objects.filter(
            usuario=self.request.user,
            apunte_id=self.kwargs["apunte_pk"],
        ).select_related("apunte")

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Tu comentario se elimino correctamente.")
        return response

    def get_success_url(self):
        return (
            reverse("apunte_detail", kwargs={"pk": self.object.apunte_id})
            + "#comentarios"
        )


class PerfilEditView(LoginRequiredMixin, UpdateView):
    """Actualiza los datos del perfil del usuario en sesion."""

    form_class = PerfilForm
    template_name = "perfil_editar.html"
    success_url = reverse_lazy("perfil")

    def get_object(self, queryset=None):
        return self.request.user

    def post(self, request, *args, **kwargs):
        # El nombre de la foto hay que capturarlo antes de validar: full_clean()
        # corre durante is_valid() y ya pisa instance.foto_perfil con la foto
        # nueva (o la vacia), de modo que despues se pierde la referencia al
        # archivo viejo que hay que borrar del disco.
        self._foto_anterior = request.user.foto_perfil.name or ""
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        # Se mira request.FILES y no cleaned_data["foto_perfil"]: FileField.clean
        # devuelve como "dato inicial" la foto que ya existe, asi que sin subir
        # nada cleaned_data traeria la vieja y no se podria distinguir.
        foto_nueva = self.request.FILES.get("foto_perfil")
        eliminar = form.cleaned_data.get("eliminar_foto")
        # Se borra el archivo viejo si se reemplaza o si el usuario lo elimina.
        if getattr(self, "_foto_anterior", "") and (foto_nueva or eliminar):
            default_storage.delete(self._foto_anterior)
        # Sin foto nueva, marcar el checkbox deja el campo vacio -> DiceBear.
        if eliminar and not foto_nueva:
            form.instance.foto_perfil = None
        response = super().form_valid(form)
        messages.success(self.request, "Tus datos se actualizaron correctamente.")
        return response


class PerfilPublicoView(DetailView):
    """Perfil publico de un usuario y sus apuntes visibles."""

    model = UsuarioCustom
    template_name = "perfil_publico.html"
    context_object_name = "perfil_usuario"
    slug_field = "username"
    slug_url_kwarg = "username"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        usuario = self.object
        apuntes = _apuntes_visibles(
            Apunte.objects.filter(usuario=usuario)
            .select_related("materia", "carrera")
            .prefetch_related("materia__carreras_en__carrera"),
            self.request.user,
        ).order_by("-fecha_creacion")
        context["total_apuntes"] = apuntes.count()
        context["apuntes"] = Paginator(apuntes, PUNTOS_POR_PAGINA).get_page(
            self.request.GET.get("page")
        )
        context["es_uno_mismo"] = (
            self.request.user.is_authenticated
            and self.request.user.pk == usuario.pk
        )
        context["colecciones"] = Coleccion.objects.filter(
            usuario=usuario, es_publico=True
        )
        return context


class FotoPerfilView(View):
    """Sirve la foto de perfil sin exponer la URL del almacenamiento.

    Con Supabase el bucket es privado y las URLs firmadas caducan; esta vista
    mantiene el mismo contrato que el avatar de DiceBear y funciona igual con
    el almacenamiento local y con S3.
    """

    http_method_names = ["get"]

    def get(self, request, username, *args, **kwargs):
        usuario = get_object_or_404(UsuarioCustom, username=username)
        if not usuario.foto_perfil:
            raise Http404("Este usuario no tiene foto de perfil.")
        try:
            archivo = usuario.foto_perfil.open("rb")
        except Exception as error:  # noqa: BLE001 - storage local o remoto
            logger.warning(
                "No se pudo abrir la foto de %s: %s", username, error
            )
            raise Http404("La foto de perfil ya no esta disponible.")
        tipo, _ = mimetypes.guess_type(usuario.foto_perfil.name)
        return FileResponse(
            archivo, content_type=tipo or "application/octet-stream"
        )


class ColeccionExplorarListView(ListView):
    model = Coleccion
    template_name = "colecciones_explorar.html"
    context_object_name = "colecciones"
    paginate_by = 12

    def get_queryset(self):
        queryset = (
            Coleccion.objects.filter(es_publico=True)
            .select_related("usuario")
            .annotate(
                total_apuntes=Count(
                    "apuntes", filter=Q(apuntes__es_publico=True)
                )
            )
            .prefetch_related(
                Prefetch(
                    "apuntes",
                    queryset=Apunte.objects.filter(es_publico=True)
                    .select_related("materia")
                    .order_by(),
                )
            )
            .order_by("-fecha_creacion")
        )
        busqueda = self.request.GET.get("q", "").strip()
        if busqueda:
            queryset = queryset.filter(
                Q(titulo__icontains=busqueda) | Q(descripcion__icontains=busqueda)
            )
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["busqueda"] = self.request.GET.get("q", "").strip()
        for coleccion in context["colecciones"]:
            coleccion.materias_visibles = sorted(
                {apunte.materia.nombre for apunte in coleccion.apuntes.all()}
            )
        return context


class ColeccionListView(LoginRequiredMixin, ListView):
    """Colecciones del usuario en sesion."""

    model = Coleccion
    template_name = "colecciones.html"
    context_object_name = "colecciones"

    def get_queryset(self):
        queryset = (
            Coleccion.objects.filter(usuario=self.request.user)
            .annotate(total_apuntes=Count("apuntes"))
            .order_by("-fecha_creacion")
        )
        busqueda = self.request.GET.get("q", "").strip()
        if busqueda:
            queryset = queryset.filter(
                Q(titulo__icontains=busqueda)
                | Q(descripcion__icontains=busqueda)
            )
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        colecciones = list(context["colecciones"])
        context["colecciones_publicas"] = [c for c in colecciones if c.es_publico]
        context["colecciones_privadas"] = [c for c in colecciones if not c.es_publico]
        context["busqueda"] = self.request.GET.get("q", "").strip()
        return context


class ColeccionDetailView(DetailView):
    """Detalle de una coleccion. Publica por enlace; privada solo para el duenio."""

    model = Coleccion
    template_name = "coleccion_detail.html"
    context_object_name = "coleccion"

    def get_queryset(self):
        qs = Coleccion.objects.select_related("usuario")
        user = self.request.user
        if user.is_authenticated:
            return qs.filter(Q(es_publico=True) | Q(usuario=user))
        return qs.filter(es_publico=True)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        coleccion = self.object
        es_duenio = (
            self.request.user.is_authenticated
            and coleccion.usuario_id == self.request.user.pk
        )
        apuntes = coleccion.apuntes.select_related(
            "materia", "usuario", "carrera"
        ).prefetch_related("materia__carreras_en__carrera")
        if not es_duenio:
            apuntes = _apuntes_visibles(apuntes, self.request.user)
        context["apuntes"] = apuntes.order_by("-fecha_creacion")
        context["es_duenio"] = es_duenio
        if es_duenio:
            ya_en_coleccion = coleccion.apuntes.values("pk")
            disponibles = _apuntes_visibles(
                Apunte.objects.select_related("materia", "usuario", "carrera").prefetch_related(
                    "materia__carreras_en__carrera"
                ),
                self.request.user,
            ).exclude(pk__in=ya_en_coleccion)
            if coleccion.es_publico:
                disponibles = disponibles.exclude(es_publico=False, usuario=self.request.user)
            busqueda = self.request.GET.get("q", "").strip()
            if busqueda:
                disponibles = disponibles.filter(
                    Q(titulo__icontains=busqueda)
                    | Q(materia__nombre__icontains=busqueda)
                )
            context["apuntes_disponibles"] = disponibles.order_by("-fecha_creacion")
            context["busqueda_disponibles"] = busqueda
        return context


class ColeccionCreateView(LoginRequiredMixin, CreateView):
    model = Coleccion
    form_class = ColeccionForm
    template_name = "coleccion_form.html"

    def form_valid(self, form):
        form.instance.usuario = self.request.user
        response = super().form_valid(form)
        messages.success(self.request, "Tu colección se creó correctamente.")
        return response

    def get_success_url(self):
        return reverse("coleccion_detail", kwargs={"pk": self.object.pk})


class ColeccionUpdateView(LoginRequiredMixin, UpdateView):
    model = Coleccion
    form_class = ColeccionForm
    template_name = "coleccion_form.html"

    def get_queryset(self):
        return Coleccion.objects.filter(usuario=self.request.user)

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "La colección se actualizó correctamente.")
        return response

    def get_success_url(self):
        return reverse("coleccion_detail", kwargs={"pk": self.object.pk})


class ColeccionDeleteView(LoginRequiredMixin, DeleteView):
    model = Coleccion
    template_name = "coleccion_confirm_delete.html"
    success_url = reverse_lazy("colecciones")

    def get_queryset(self):
        return Coleccion.objects.filter(usuario=self.request.user)


class ColeccionAlternarApunteView(LoginRequiredMixin, View):
    """Agrega o quita un apunte de una coleccion propia (toggle por POST)."""

    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        coleccion = get_object_or_404(
            Coleccion, pk=kwargs["pk"], usuario=request.user
        )
        apunte = get_object_or_404(Apunte, pk=kwargs["apunte_pk"])
        if not apunte.es_visible_para(request.user):
            raise Http404("El apunte no existe.")
        if coleccion.apuntes.filter(pk=apunte.pk).exists():
            coleccion.apuntes.remove(apunte)
            messages.info(request, "Se quitó el apunte de la colección.")
        else:
            coleccion.apuntes.add(apunte)
            messages.success(request, "Se agregó el apunte a la colección.")
        predeterminado = reverse(
            "coleccion_detail", kwargs={"pk": coleccion.pk}
        )
        destino = request.POST.get("next") or predeterminado
        if not url_has_allowed_host_and_scheme(
            destino,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            destino = predeterminado
        return redirect(destino)


class ReporteCreateView(LoginRequiredMixin, CreateView):
    """Reporte de un apunte, su video o un comentario. Solo con sesion."""

    model = Reporte
    form_class = ReporteForm
    template_name = "reporte_form.html"

    def _obtener_objeto(self):
        tipo = self.kwargs["tipo"]
        pk = self.kwargs["pk"]
        if tipo not in Reporte.Elementos.values:
            raise Http404("El tipo de reporte no es valido.")
        apuntes_visibles = _apuntes_visibles(Apunte.objects.all(), self.request.user)
        if tipo == Reporte.Elementos.COMENTARIO:
            comentario = get_object_or_404(
                CalificacionComentario.objects.filter(apunte__in=apuntes_visibles),
                pk=pk,
            )
            return tipo, comentario, comentario.apunte
        apunte = get_object_or_404(apuntes_visibles, pk=pk)
        if tipo == Reporte.Elementos.VIDEO and not es_url_youtube(apunte.url_youtube):
            raise Http404("Este apunte no tiene un video para reportar.")
        return tipo, apunte, apunte

    def _reporte_existente(self, tipo, objeto):
        filtro = (
            {"comentario": objeto}
            if tipo == Reporte.Elementos.COMENTARIO
            else {"apunte": objeto, "elemento": tipo}
        )
        return Reporte.objects.filter(
            reportante=self.request.user,
            estado=Reporte.Estados.PENDIENTE,
            **filtro,
        ).exists()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        tipo, objeto, apunte = self._obtener_objeto()
        context["tipo"] = tipo
        context["objeto"] = objeto
        context["apunte"] = apunte
        return context

    def form_valid(self, form):
        tipo, objeto, apunte = self._obtener_objeto()
        if self._reporte_existente(tipo, objeto):
            messages.info(self.request, "Ya reportaste este contenido.")
            return redirect(apunte.get_absolute_url())
        form.instance.reportante = self.request.user
        form.instance.elemento = tipo
        if tipo == Reporte.Elementos.COMENTARIO:
            form.instance.comentario = objeto
        else:
            form.instance.apunte = objeto
        response = super().form_valid(form)
        messages.success(self.request, "Gracias por tu reporte. Lo vamos a revisar.")
        return response

    def get_success_url(self):
        return self._obtener_objeto()[2].get_absolute_url()


class ReporteListView(LoginRequiredMixin, ListView):
    """Reportes hechos por el usuario en sesion."""

    model = Reporte
    template_name = "reportes.html"
    context_object_name = "reportes"
    paginate_by = PUNTOS_POR_PAGINA

    def get_queryset(self):
        return Reporte.objects.filter(reportante=self.request.user).select_related(
            "apunte", "comentario"
        )
