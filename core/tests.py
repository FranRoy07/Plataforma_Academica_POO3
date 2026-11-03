import json
import re
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
from urllib.parse import urlparse

from django.conf import settings
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.template import Context, Template
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from . import busqueda_academica
from .forms import ApunteForm
from .models import (
    CARRERA_LICENCIATURA,
    CARRERA_REDES,
    CARRERA_WEB,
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
from .previews import generar_preview, icono_para_extension, preview_bytes
from .storage import SupabaseS3Storage
from .validators import (
    TAMANIO_MAXIMO_ARCHIVO,
    TAMANIO_MAXIMO_FOTO,
    TAMANIO_MAXIMO_GRABACION,
    validar_tamanio_foto,
)

PDF = b"%PDF-1.4 contenido de prueba"


def archivo_pdf(nombre="apunte.pdf"):
    return SimpleUploadedFile(nombre, PDF, content_type="application/pdf")


def archivo_png(nombre="imagen.png"):
    from PIL import Image

    bufer = BytesIO()
    Image.new("RGB", (24, 12), "red").save(bufer, format="PNG")
    return SimpleUploadedFile(nombre, bufer.getvalue(), content_type="image/png")


def archivo_grabacion(nombre="clase.mp3", content_type="audio/mpeg"):
    return SimpleUploadedFile(nombre, b"ID3" + b"0" * 32, content_type=content_type)


class SupabaseS3StorageTests(SimpleTestCase):
    def test_asigna_claves_unicas_sin_comprobar_si_existen(self):
        storage = SupabaseS3Storage()
        with mock.patch.object(
            storage, "exists", side_effect=AssertionError("No debe consultar S3")
        ):
            primera = storage.get_available_name(
                "apuntes_archivos/parte2.pdf", max_length=100
            )
            segunda = storage.get_available_name(
                "apuntes_archivos/parte2.pdf", max_length=100
            )

        self.assertNotEqual(primera, segunda)
        self.assertEqual(Path(primera).name, "parte2.pdf")
        self.assertEqual(Path(segunda).name, "parte2.pdf")
        self.assertTrue(primera.startswith("apuntes_archivos/"))
        self.assertTrue(segunda.startswith("apuntes_archivos/"))

    def test_respeta_la_longitud_maxima_del_campo(self):
        storage = SupabaseS3Storage()
        nombre = storage.get_available_name(
            f"apuntes_archivos/{'a' * 90}.pdf", max_length=100
        )

        self.assertLessEqual(len(nombre), 100)
        self.assertTrue(nombre.endswith(".pdf"))

    def test_normaliza_nombres_con_tildes_para_supabase(self):
        storage = SupabaseS3Storage()
        nombre = storage.get_available_name(
            "apuntes_pdf/Unidad_1_-_Ciclos_de_captación-ejecución_interrupci.pdf",
            max_length=255,
        )

        self.assertTrue(nombre.isascii())
        self.assertTrue(
            nombre.endswith("Unidad_1_-_Ciclos_de_captacion-ejecucion_interrupci.pdf")
        )


def carrera(nombre, sigla="", orden=0):
    """Devuelve la carrera del plan; la crea si el seed no la trajo."""
    return Carrera.objects.get_or_create(
        nombre=nombre, defaults={"sigla": sigla, "orden": orden}
    )[0]


class DatosDePruebaMixin:
    """Crea usuario, carrera, materia y apunte base usando un MEDIA_ROOT temporal.

    Aislar MEDIA_ROOT a nivel de clase evita que la suite escriba en media/.
    """

    @classmethod
    def setUpClass(cls):
        cls._media = TemporaryDirectory()
        cls._override = override_settings(MEDIA_ROOT=cls._media.name)
        cls._override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._override.disable()
        cls._media.cleanup()

    def setUp(self):
        self.user = UsuarioCustom.objects.create_user(
            username="estudiante",
            password="Clave-segura-123",
            carrera=CARRERA_LICENCIATURA,
        )
        self.carrera = carrera(CARRERA_LICENCIATURA, "LIC", 1)
        self.materia = Materia.objects.create(nombre="Programación", codigo="POO3")
        MateriaEnCarrera.objects.create(
            materia=self.materia, carrera=self.carrera, anio=3
        )
        self.apunte = Apunte.objects.create(
            titulo="Introducción a Django",
            descripcion="Apunte de prueba",
            archivo=archivo_pdf("django.pdf"),
            usuario=self.user,
            materia=self.materia,
            carrera=self.carrera,
        )


class PlantillasSanidadTests(SimpleTestCase):
    """Chequeos sobre los archivos de templates, sin tocar la base de datos."""

    def test_no_hay_comentarios_django_multilinea(self):
        # El lexer de Django usa r"{#.*?#}" y el punto NO matchea \n. Un comentario
        # de dos lineas no se reconoce, se escapa y aparece como texto literal en
        # el HTML: ya rompio la navbar y los formularios de acceso tres veces.
        #
        # Regla: toda linea que abre "{#" tiene que cerrarla en la misma linea.
        offending = []
        for ruta in sorted(Path(settings.BASE_DIR / "templates").rglob("*.html")):
            for numero, linea in enumerate(
                ruta.read_text(encoding="utf-8").splitlines(), start=1
            ):
                if "{#" in linea and "#}" not in linea:
                    relativa = ruta.relative_to(settings.BASE_DIR)
                    offending.append(f"{relativa}:{numero}")

        self.assertEqual(offending, [], offending)


class PwaTests(SimpleTestCase):
    """El aviso de PWA: el boton de instalar se ve siempre, no solo si el
    navegador dispara `beforeinstallprompt`."""

    def test_el_boton_de_instalar_es_visible_para_el_anonimo(self):
        html = (settings.BASE_DIR / "templates" / "base.html").read_text(
            encoding="utf-8"
        )

        # Visible de entrada: es la señal de que la app se puede instalar.
        self.assertIn('id="btn-instalar" class="btn btn-sm au-nav-btn"', html)
        self.assertNotIn('id="btn-instalar" class="btn btn-sm au-nav-btn d-none"', html)
        self.assertIn("bi-phone", html)

    def test_el_boton_tiene_nombre_accesible_y_ayuda(self):
        html = (settings.BASE_DIR / "templates" / "base.html").read_text(
            encoding="utf-8"
        )

        # El icono es aria-hidden: sin aria-label el nombre accesible queda vacio
        # en pantallas chicas, donde el texto esta oculto.
        self.assertIn('aria-label="Instalar la app en este dispositivo"', html)
        self.assertIn('aria-describedby="ayuda-instalar"', html)
        self.assertIn('id="ayuda-instalar"', html)

    def test_el_js_ofrece_instalar_y_avisa_cuando_no_hay_prompt_nativo(self):
        js = (settings.BASE_DIR / "static" / "js" / "app.js").read_text(
            encoding="utf-8"
        )

        self.assertIn("beforeinstallprompt", js)
        # iOS no dispara beforeinstallprompt: en vez de un boton muerto, avisa.
        self.assertIn("mostrarPopup", js)
        self.assertIn("Agregar a pantalla de inicio", js)
        # El popup ofrece la instalacion real cuando el evento llego.
        self.assertIn('data-accion="instalar"', js)
        self.assertIn("promptNativo", js)
        # Y si ya esta instalada como app, el boton se oculta.
        self.assertIn("(display-mode: standalone)", js)

    def test_el_popup_de_instalar_es_flotante_y_se_solo(self):
        """El aviso va anclado con position:fixed y con auto-cierre: insertado en
        el flujo del header empujaba la pagina y se leia feo."""
        css = (settings.BASE_DIR / "static" / "css" / "app.css").read_text(
            encoding="utf-8"
        )
        js = (settings.BASE_DIR / "static" / "js" / "app.js").read_text(
            encoding="utf-8"
        )

        bloque = css.split(".au-toast-instalar {")[1].split("}")[0]
        self.assertIn("position: fixed", bloque)
        self.assertNotIn("margin:", bloque)
        # El tiempo en ms vive solo en el JS y se pasa al CSS como variable.
        self.assertIn("MS_POPUP", js)
        self.assertIn("--au-toast-duracion", js)
        self.assertIn("var(--au-toast-duracion", css)
        self.assertIn("au-toast-contar", css)

    def test_el_manifest_declara_standalone_y_los_iconos(self):
        manifest = (settings.BASE_DIR / "static" / "manifest.json").read_text(
            encoding="utf-8"
        )
        datos = json.loads(manifest)

        self.assertEqual(datos["display"], "standalone")
        self.assertTrue(datos["short_name"])
        tamanos = {icono["sizes"] for icono in datos["icons"]}
        self.assertIn("192x192", tamanos)
        self.assertIn("512x512", tamanos)
        # Un icono maskable es lo que Android usa para las formas recortadas.
        propositos = {icono.get("purpose") for icono in datos["icons"]}
        self.assertIn("maskable", propositos)

    def test_la_version_de_cache_del_service_worker_cambio(self):
        """Bumpear CACHE_VERSION es lo que invalida el SW cacheado en los
        telefonos ya instalados. Sin esto, un usuario ve la version vieja."""
        sw = (settings.BASE_DIR / "static" / "js" / "sw.js").read_text(
            encoding="utf-8"
        )

        self.assertIn('const CACHE_VERSION = "v9";', sw)

    def test_el_service_worker_se_sirve_desde_la_raiz(self):
        response = self.client.get("/sw.js")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Service-Worker-Allowed"], "/")
        self.assertEqual(response["Content-Type"], "application/javascript")


class AccesibilidadTests(SimpleTestCase):
    """El selector de daltonismo/contraste del footer y su cadena CSS + JS."""

    def test_el_selector_de_accesibilidad_esta_en_el_footer(self):
        html = (settings.BASE_DIR / "templates" / "base.html").read_text(
            encoding="utf-8"
        )

        self.assertIn('id="filtro-daltonismo"', html)
        for valor in (
            "normal",
            "protanopia",
            "deuteranopia",
            "tritanopia",
            "contraste",
            "escala_grises",
        ):
            self.assertIn(f'value="{valor}"', html)

    def test_el_js_aplica_el_filtro_y_lo_persiste(self):
        js = (settings.BASE_DIR / "static" / "js" / "app.js").read_text(
            encoding="utf-8"
        )

        self.assertIn("filtro-daltonismo", js)
        self.assertIn("au-vision-", js)
        self.assertIn('localStorage.setItem("accesibilidad"', js)

    def test_el_css_tiene_las_clases_de_vision(self):
        css = (settings.BASE_DIR / "static" / "css" / "app.css").read_text(
            encoding="utf-8"
        )

        for valor in (
            "protanopia",
            "deuteranopia",
            "tritanopia",
            "contraste",
            "escala_grises",
        ):
            self.assertIn(f"html.au-vision-{valor}", css)


class PlataformaViewsTests(DatosDePruebaMixin, TestCase):
    def test_home_lists_notes_and_searches_by_subject(self):
        response = self.client.get(reverse("home"), {"q": "Programación"})

        self.assertContains(response, "Introducción a Django")
        self.assertEqual(len(response.context["apuntes"]), 1)

    def test_home_search_without_results_shows_empty_state(self):
        response = self.client.get(reverse("home"), {"q": "inexistente"})

        self.assertEqual(len(response.context["apuntes"]), 0)
        self.assertContains(response, "No hay ningún apunte relacionado con los filtros aplicados")

    def test_home_paginates_results(self):
        # La vista pagina de a 12; con 13 apuntes hay una segunda pagina.
        for numero in range(12):
            Apunte.objects.create(
                titulo=f"Apunte {numero}",
                descripcion="Para probar la paginacion",
                archivo=archivo_pdf(f"extra-{numero}.pdf"),
                usuario=self.user,
                materia=self.materia,
                carrera=self.carrera,
            )

        primera = self.client.get(reverse("home"))
        segunda = self.client.get(reverse("home"), {"page": 2})

        self.assertEqual(primera.context["page_obj"].number, 1)
        self.assertEqual(len(primera.context["apuntes"]), 12)
        self.assertEqual(segunda.context["page_obj"].number, 2)
        self.assertEqual(len(segunda.context["apuntes"]), 1)
        self.assertTrue(primera.context["page_obj"].has_other_pages())

    def test_registration_creates_and_authenticates_custom_user(self):
        response = self.client.post(
            reverse("registro"),
            {
                "username": "nueva",
                "first_name": "Nueva",
                "last_name": "Persona",
                "email": "nueva@example.com",
                "carrera": CARRERA_LICENCIATURA,
                "password1": "Una-clave-segura-123",
                "password2": "Una-clave-segura-123",
            },
        )

        self.assertRedirects(response, reverse("home"))
        self.assertTrue(UsuarioCustom.objects.filter(username="nueva").exists())
        self.assertTrue(self.client.session.get("_auth_user_id"))

    def test_registration_rejects_an_email_already_used(self):
        UsuarioCustom.objects.create_user(
            username="ocupado", email="ocupado@example.com", password="Clave-segura-123"
        )

        response = self.client.post(
            reverse("registro"),
            {
                "username": "nueva",
                "email": "ocupado@example.com",
                "carrera": CARRERA_LICENCIATURA,
                "password1": "Una-clave-segura-123",
                "password2": "Una-clave-segura-123",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Ya existe una cuenta registrada con este email")
        self.assertFalse(UsuarioCustom.objects.filter(username="nueva").exists())

    def test_registration_redirects_when_already_authenticated(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("registro"))

        self.assertRedirects(response, reverse("home"))

    def test_registration_rejects_mismatched_passwords(self):
        response = self.client.post(
            reverse("registro"),
            {
                "username": "nueva",
                "password1": "Una-clave-segura-123",
                "password2": "Otra-clave-distinta-999",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "no coinciden entre si")
        self.assertFalse(UsuarioCustom.objects.filter(username="nueva").exists())

    def test_login_creates_session_and_honors_next(self):
        response = self.client.post(
            reverse("login"),
            {
                "username": "estudiante",
                "password": "Clave-segura-123",
                "next": reverse("apunte_nuevo"),
            },
        )

        self.assertRedirects(response, reverse("apunte_nuevo"))
        self.assertEqual(
            self.client.session.get("_auth_user_id"), str(self.user.pk)
        )

    def test_login_with_wrong_password_does_not_open_session(self):
        response = self.client.post(
            reverse("login"),
            {"username": "estudiante", "password": "Clave-equivocada-999"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "alert-danger")
        self.assertIsNone(self.client.session.get("_auth_user_id"))

    def test_login_page_disables_native_validation(self):
        response = self.client.get(reverse("login"))

        self.assertContains(response, "novalidate")

    def test_el_html_renderizado_no_muestra_sintaxis_de_template(self):
        # El testigo de que no se escapo ninguna etiqueta {# #} ni {% %}.
        for nombre in ("home", "login", "registro"):
            with self.subTest(vista=nombre):
                html = self.client.get(reverse(nombre)).content.decode()

                self.assertNotIn("{#", html)
                self.assertNotIn("#}", html)
                self.assertNotIn("{%", html)

    def test_registration_password_labels_stay_spanish_with_errors(self):
        # El label lo captura el BoundField al crearse, asi que un form con
        # errores es el caso que revela si el parcheo del label se perdio.
        response = self.client.post(
            reverse("registro"),
            {
                "username": "nueva",
                "password1": "Una-clave-segura-123",
                "password2": "Otra-clave-distinta-999",
            },
        )

        self.assertContains(response, "Repetir contraseña")
        self.assertNotContains(response, "Confirmación de contraseña")

    def test_form_fields_expose_the_ids_aria_describedby_points_to(self):
        response = self.client.post(
            reverse("registro"),
            {
                "username": "nueva",
                "email": "no-es-un-email",
                "password1": "123",
                "password2": "999",
            },
        )

        html = response.content.decode()
        referenciados = set()
        for grupo in re.findall(r'aria-describedby="([^"]+)"', html):
            referenciados.update(grupo.split())
        existentes = set(re.findall(r'id="([^"]+)"', html))

        self.assertTrue(referenciados)
        self.assertEqual(referenciados - existentes, set())

    def test_upload_requires_authentication(self):
        response = self.client.get(reverse("apunte_nuevo"))

        self.assertRedirects(
            response, f"{reverse('login')}?next={reverse('apunte_nuevo')}"
        )

    def test_authenticated_user_can_upload_a_file(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("apunte_nuevo"),
            {
                "titulo": "Nuevo material",
                "descripcion": "Notas de la clase",
                "archivo": archivo_pdf("nuevo.pdf"),
                "materia": self.materia.pk,
                "url_youtube": "",
                "es_publico": "on",
            },
        )

        nuevo_apunte = Apunte.objects.get(titulo="Nuevo material")
        self.assertRedirects(
            response,
            reverse("apunte_detail", kwargs={"pk": nuevo_apunte.pk}),
        )
        self.assertEqual(nuevo_apunte.usuario, self.user)
        self.assertTrue(
            nuevo_apunte.archivo.storage.exists(nuevo_apunte.archivo.name)
        )

    def test_upload_creates_the_additional_files_from_the_formset(self):
        self.client.force_login(self.user)

        self.client.post(
            reverse("apunte_nuevo"),
            {
                "titulo": "Con adjuntos",
                "descripcion": "Notas",
                "archivo": archivo_pdf("principal.pdf"),
                "materia": self.materia.pk,
                "url_youtube": "",
                "es_publico": "on",
                "archivos-TOTAL_FORMS": "1",
                "archivos-INITIAL_FORMS": "0",
                "archivos-MIN_NUM_FORMS": "0",
                "archivos-MAX_NUM_FORMS": "1000",
                "archivos-0-titulo_archivo": "Parte 1",
                "archivos-0-archivo": archivo_pdf("parte1.pdf"),
            },
        )

        apunte = Apunte.objects.get(titulo="Con adjuntos")
        self.assertEqual(apunte.archivos_adicionales.count(), 1)
        self.assertEqual(
            apunte.archivos_adicionales.first().titulo_archivo, "Parte 1"
        )

    def test_upload_rejects_an_unsupported_extension(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("apunte_nuevo"),
            {
                "titulo": "Archivo inválido",
                "descripcion": "No es un formato permitido",
                "archivo": SimpleUploadedFile(
                    "notas.exe", b"binario", content_type="application/octet-stream"
                ),
                "materia": self.materia.pk,
                "url_youtube": "",
                "es_publico": "on",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Apunte.objects.filter(titulo="Archivo inválido").exists())

    def test_upload_rejects_a_file_over_the_size_limit(self):
        self.client.force_login(self.user)
        enorme = SimpleUploadedFile(
            "enorme.pdf",
            b"%PDF-1.4" + b"0" * (TAMANIO_MAXIMO_ARCHIVO + 1),
            content_type="application/pdf",
        )

        response = self.client.post(
            reverse("apunte_nuevo"),
            {
                "titulo": "Archivo gigante",
                "descripcion": "Supera el limite",
                "archivo": enorme,
                "materia": self.materia.pk,
                "url_youtube": "",
                "es_publico": "on",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "supera el limite de 10 MB")
        self.assertFalse(Apunte.objects.filter(titulo="Archivo gigante").exists())

    def test_publishing_a_note_shows_a_confirmation_message(self):
        self.client.force_login(self.user)

        self.client.post(
            reverse("apunte_nuevo"),
            {
                "titulo": "Con mensaje",
                "descripcion": "Nota publicada",
                "archivo": archivo_pdf("mensaje.pdf"),
                "materia": self.materia.pk,
                "url_youtube": "",
                "es_publico": "on",
            },
        )

        respuesta = self.client.get(reverse("home"))

        mensajes = [str(m) for m in respuesta.context["messages"]]
        self.assertIn("Tu apunte se publico correctamente.", mensajes)
        self.assertContains(respuesta, "Tu apunte se publico correctamente.")

    def test_detail_embeds_supported_youtube_url_and_offers_download(self):
        self.apunte.url_youtube = "https://youtu.be/abcdefghijk"
        self.apunte.save(update_fields=["url_youtube"])
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("apunte_detail", kwargs={"pk": self.apunte.pk})
        )

        self.assertContains(
            response, "https://www.youtube-nocookie.com/embed/abcdefghijk"
        )
        contenido = response.content.decode()
        self.assertLess(
            contenido.index(reverse("apunte_visor", kwargs={"pk": self.apunte.pk})),
            contenido.index("https://www.youtube-nocookie.com/embed/abcdefghijk"),
        )
        self.assertContains(response, "Descargar archivo")
        # El archivo ya no se enlaza a /media/: pasa por la vista con login.
        self.assertContains(
            response, reverse("apunte_descargar", kwargs={"pk": self.apunte.pk})
        )

    # --- Acceso segun estado de autenticacion ---

    def test_anonimo_ve_la_lista_de_apuntes(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Introducción a Django")

    def test_anonimo_ve_el_detalle_sin_el_contenido_bloqueado(self):
        self.apunte.url_youtube = "https://youtu.be/abcdefghijk"
        self.apunte.save(update_fields=["url_youtube"])

        response = self.client.get(
            reverse("apunte_detail", kwargs={"pk": self.apunte.pk})
        )

        self.assertEqual(response.status_code, 200)

        # El documento no debe filtrar ni el archivo ni el video.
        self.assertNotContains(response, self.apunte.archivo.url)
        self.assertNotContains(response, "youtube-nocookie.com")
        self.assertNotContains(response, "<iframe")

        # CAMBIO INTENCIONAL: el boton de descarga ahora SI aparece, pero
        # deshabilitado. Pasa a ser parte de la promesa de la pagina: el
        # anonimo tiene que ver que el apunte es descargable y que le falta
        # iniciar sesion. Lo que no puede es la URL del archivo.
        self.assertContains(response, "Descargar archivo")
        self.assertContains(response, "Requiere iniciar sesión")
        self.assertNotContains(
            response, reverse("apunte_descargar", kwargs={"pk": self.apunte.pk})
        )

        # El video bloqueado se explica explicitamente, no con un gate generico.
        self.assertContains(response, "Video bloqueado para visitantes")

        # Pero si los metadatos y el CTA.
        self.assertContains(response, "Introducción a Django")
        self.assertContains(response, "Programación")
        self.assertContains(response, "Iniciar sesión")
        self.assertContains(response, "Crear cuenta")
        self.assertContains(response, f"/login/?next=/apuntes/{self.apunte.pk}/")

    def test_anonimo_solo_ve_un_extracto_de_la_descripcion(self):
        completa = " ".join(f"palabra{numero}" for numero in range(120))
        self.apunte.descripcion = completa
        self.apunte.save(update_fields=["descripcion"])

        anonimo = self.client.get(
            reverse("apunte_detail", kwargs={"pk": self.apunte.pk})
        )

        self.assertNotContains(anonimo, "palabra100")
        self.assertContains(anonimo, "palabra0")

        self.client.force_login(self.user)
        autenticado = self.client.get(
            reverse("apunte_detail", kwargs={"pk": self.apunte.pk})
        )

        self.assertContains(autenticado, "palabra119")

    def test_autenticado_ve_el_detalle_con_la_descarga_habilitada(self):
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("apunte_detail", kwargs={"pk": self.apunte.pk})
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Descargar archivo")
        # El enlace apunta a la vista protegida, no a /media/...: por eso el
        # HTML autenticado tampoco debe filtrar la URL cruda del archivo.
        self.assertContains(
            response, reverse("apunte_descargar", kwargs={"pk": self.apunte.pk})
        )
        self.assertNotContains(response, self.apunte.archivo.url)

    def test_autenticado_ve_el_video_embebido(self):
        self.apunte.url_youtube = "https://www.youtube.com/watch?v=abcdefghijk"
        self.apunte.save(update_fields=["url_youtube"])
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("apunte_detail", kwargs={"pk": self.apunte.pk})
        )

        self.assertContains(
            response, "https://www.youtube-nocookie.com/embed/abcdefghijk"
        )

    def test_detalle_muestra_pdf_completo_y_no_preview_separada(self):
        self.apunte.preview_pdf = archivo_png("preview.png")
        self.apunte.save(update_fields=["preview_pdf"])
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("apunte_detail", kwargs={"pk": self.apunte.pk})
        )

        self.assertContains(
            response, reverse("apunte_visor", kwargs={"pk": self.apunte.pk})
        )
        self.assertNotContains(
            response, reverse("apunte_preview", kwargs={"pk": self.apunte.pk})
        )

    def test_visor_pdf_permite_iframe_del_mismo_origen(self):
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("apunte_visor", kwargs={"pk": self.apunte.pk})
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Frame-Options"], "SAMEORIGIN")
        response.close()

    def test_detail_returns_404_for_missing_note(self):
        response = self.client.get(reverse("apunte_detail", kwargs={"pk": 9999}))

        self.assertEqual(response.status_code, 404)

    def test_perfil_requires_authentication(self):
        response = self.client.get(reverse("perfil"))

        self.assertRedirects(
            response, f"{reverse('login')}?next={reverse('perfil')}"
        )

    def test_logout_requires_post(self):
        self.client.force_login(self.user)

        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)

        response = self.client.post(reverse("logout"))
        self.assertRedirects(response, reverse("home"))
        self.assertNotIn("_auth_user_id", self.client.session)

    # --- Filtros por carrera y año ---

    def test_home_filtra_por_carrera(self):
        web = carrera(CARRERA_WEB, "WEB", 3)
        MateriaEnCarrera.objects.create(materia=self.materia, carrera=web, anio=1)
        Apunte.objects.create(
            titulo="De web",
            descripcion="Desc",
            archivo=archivo_pdf("web.pdf"),
            usuario=self.user,
            materia=self.materia,
            carrera=web,
        )

        # El apunte base es de la Licenciatura; el nuevo es de Web.
        de_licenciatura = self.client.get(reverse("home"), {"carrera": self.carrera.pk})
        self.assertEqual(
            {a.titulo for a in de_licenciatura.context["apuntes"]},
            {"Introducción a Django"},
        )

        de_web = self.client.get(reverse("home"), {"carrera": web.pk})
        self.assertEqual(
            {a.titulo for a in de_web.context["apuntes"]}, {"De web"}
        )

    def test_home_filtra_por_anio_sin_carrera(self):
        # El apunte sin carrera cae al año de referencia (3.º de la Licenciatura).
        response = self.client.get(reverse("home"), {"anio": 3})
        self.assertEqual(len(response.context["apuntes"]), 1)

        response = self.client.get(reverse("home"), {"anio": 1})
        self.assertEqual(len(response.context["apuntes"]), 0)

    # --- Tests de "Mis Apuntes" ---

    def test_detail_no_tiene_seccion_resumen(self):
        response = self.client.get(reverse("apunte_detail", kwargs={"pk": self.apunte.pk}))
        self.assertNotContains(response, "Resumen automático")
        self.assertNotContains(response, "Generar resumen")
        self.assertNotContains(response, "Regenerar")

    def test_mis_apuntes_lista_solo_del_usuario(self):
        user_b = UsuarioCustom.objects.create_user(username="otro", password="Clave-segura-123")
        Apunte.objects.create(titulo="Apunte de B", descripcion="Desc", archivo=archivo_pdf("b.pdf"), usuario=user_b, materia=self.materia)
        Apunte.objects.create(titulo="Otro de B", descripcion="Desc", archivo=archivo_pdf("b2.pdf"), usuario=user_b, materia=self.materia)

        self.client.force_login(self.user)
        response_a = self.client.get(reverse("mis_apuntes"))
        self.assertEqual(len(response_a.context["apuntes"]), 1)

        self.client.force_login(user_b)
        response_b = self.client.get(reverse("mis_apuntes"))
        self.assertEqual(len(response_b.context["apuntes"]), 2)

    def test_mis_apuntes_filtros_funcionan(self):
        # Crear materias distintas a la de setUp para evitar colisión
        materia_fisica = Materia.objects.create(nombre="Física", codigo="FIS")
        MateriaEnCarrera.objects.create(materia=materia_fisica, carrera=self.carrera, anio=1)
        Apunte.objects.create(titulo="Fisica I", descripcion="Desc", archivo=archivo_pdf("f.pdf"), usuario=self.user, materia=materia_fisica, carrera=self.carrera)
        materia2 = Materia.objects.create(nombre="Química", codigo="QUIM")
        MateriaEnCarrera.objects.create(materia=materia2, carrera=self.carrera, anio=1)
        Apunte.objects.create(titulo="Química Orgánica", descripcion="Desc", archivo=archivo_pdf("q.pdf"), usuario=self.user, materia=materia2, carrera=self.carrera)

        self.client.force_login(self.user)
        response = self.client.get(reverse("mis_apuntes"), {"materia": materia_fisica.pk})
        self.assertEqual(len(response.context["apuntes"]), 1)
        self.assertEqual(response.context["apuntes"][0].titulo, "Fisica I")

        response = self.client.get(reverse("mis_apuntes"), {"q": "Química"})
        self.assertEqual(len(response.context["apuntes"]), 1)
        self.assertEqual(response.context["apuntes"][0].titulo, "Química Orgánica")

    def test_mis_apuntes_empty_state_sin_apuntes(self):
        user_sin_apuntes = UsuarioCustom.objects.create_user(username="nuevo", password="Clave-segura-123")
        self.client.force_login(user_sin_apuntes)
        response = self.client.get(reverse("mis_apuntes"))
        self.assertContains(response, "Todavía no subiste ningún apunte")
        self.assertContains(response, "Subir mi primer apunte")

    def test_mis_apuntes_empty_state_con_filtros(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("mis_apuntes"), {"q": "inexistente"})
        self.assertContains(response, "No hay ningún apunte relacionado con los filtros aplicados")
        self.assertContains(response, "Limpiar filtros")

    def test_usuario_a_no_puede_editar_apunte_de_b(self):
        user_b = UsuarioCustom.objects.create_user(username="otro", password="Clave-segura-123")
        apunte_b = Apunte.objects.create(titulo="Apunte de B", descripcion="Desc", archivo=archivo_pdf("b.pdf"), usuario=user_b, materia=self.materia)

        self.client.force_login(self.user)
        response = self.client.post(reverse("apunte_editar", kwargs={"pk": apunte_b.pk}), {"titulo": "Hack"})
        self.assertEqual(response.status_code, 403)

    def test_usuario_a_no_puede_borrar_apunte_de_b(self):
        user_b = UsuarioCustom.objects.create_user(username="otro", password="Clave-segura-123")
        apunte_b = Apunte.objects.create(titulo="Apunte de B", descripcion="Desc", archivo=archivo_pdf("b.pdf"), usuario=user_b, materia=self.materia)

        self.client.force_login(self.user)
        response = self.client.post(reverse("apunte_borrar", kwargs={"pk": apunte_b.pk}))
        self.assertEqual(response.status_code, 403)

    def test_staff_puede_editar_apunte_ajeno(self):
        user_b = UsuarioCustom.objects.create_user(username="otro", password="Clave-segura-123")
        apunte_b = Apunte.objects.create(titulo="Apunte de B", descripcion="Desc", archivo=archivo_pdf("b.pdf"), usuario=user_b, materia=self.materia)
        admin = UsuarioCustom.objects.create_superuser(username="admin", email="a@b.com", password="Clave-segura-123")

        self.client.force_login(admin)
        response = self.client.post(reverse("apunte_editar", kwargs={"pk": apunte_b.pk}), {
            "titulo": "Editado por admin",
            "descripcion": "Desc",
            "archivo": archivo_pdf("admin.pdf"),
            "materia": self.materia.pk,
        })
        self.assertIn(response.status_code, (200, 302))

    def test_autor_puede_editar_y_borrar_propio(self):
        self.client.force_login(self.user)

        # Editar
        response = self.client.post(reverse("apunte_editar", kwargs={"pk": self.apunte.pk}), {
            "titulo": "Título editado",
            "descripcion": "Descripción editada",
            "archivo": archivo_pdf("editado.pdf"),
            "materia": self.materia.pk,
        })
        self.assertRedirects(response, reverse("mis_apuntes"))
        self.apunte.refresh_from_db()
        self.assertEqual(self.apunte.titulo, "Título editado")

        # Borrar
        response = self.client.post(reverse("apunte_borrar", kwargs={"pk": self.apunte.pk}))
        self.assertRedirects(response, reverse("mis_apuntes"))
        self.assertFalse(Apunte.objects.filter(pk=self.apunte.pk).exists())


class VisibilidadApuntesTests(DatosDePruebaMixin, TestCase):
    """Un apunte privado solo lo ve su autor (o el staff): 404 para el resto."""

    def setUp(self):
        super().setUp()
        self.otro = UsuarioCustom.objects.create_user(
            username="otro", password="Clave-segura-123"
        )
        self.privado = Apunte.objects.create(
            titulo="Apunte privado",
            descripcion="Solo mio",
            archivo=archivo_pdf("priv.pdf"),
            usuario=self.user,
            materia=self.materia,
            carrera=self.carrera,
            es_publico=False,
        )

    def test_anonimo_recibe_404(self):
        response = self.client.get(
            reverse("apunte_detail", kwargs={"pk": self.privado.pk})
        )
        self.assertEqual(response.status_code, 404)

    def test_tercero_autenticado_recibe_404(self):
        self.client.force_login(self.otro)
        response = self.client.get(
            reverse("apunte_detail", kwargs={"pk": self.privado.pk})
        )
        self.assertEqual(response.status_code, 404)

    def test_el_autor_si_lo_ve(self):
        self.client.force_login(self.user)
        response = self.client.get(
            reverse("apunte_detail", kwargs={"pk": self.privado.pk})
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Apunte privado")

    def test_el_listado_publico_no_muestra_privados(self):
        response = self.client.get(reverse("home"))
        self.assertNotContains(response, "Apunte privado")

    def test_el_listado_autenticado_muestra_los_privados_propios(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("home"))
        self.assertContains(response, "Apunte privado")

    def test_tercero_no_puede_descargar_el_archivo(self):
        self.client.force_login(self.otro)
        response = self.client.get(
            reverse("apunte_descargar", kwargs={"pk": self.privado.pk})
        )
        self.assertEqual(response.status_code, 404)

    def test_el_staff_ve_los_privados(self):
        admin = UsuarioCustom.objects.create_superuser(
            username="admin", email="a@b.com", password="Clave-segura-123"
        )
        self.client.force_login(admin)
        response = self.client.get(
            reverse("apunte_detail", kwargs={"pk": self.privado.pk})
        )
        self.assertEqual(response.status_code, 200)


class CarreraYAnioTests(DatosDePruebaMixin, TestCase):
    """La relacion materia-carrera y el año que se muestra en la ficha."""

    def test_anio_referencia_prefiere_la_licenciatura(self):
        web = carrera(CARRERA_WEB, "WEB", 3)
        materia = Materia.objects.create(nombre="Práctica Profesional", codigo="PPS")
        MateriaEnCarrera.objects.create(materia=materia, carrera=self.carrera, anio=5)
        MateriaEnCarrera.objects.create(materia=materia, carrera=web, anio=3)

        self.assertEqual(materia.anio_referencia, 5)
        self.assertEqual(materia.anio_en_carrera(web), 3)
        self.assertEqual(materia.anio_en_carrera(self.carrera), 5)

    def test_anio_referencia_usa_el_menor_si_no_esta_en_licenciatura(self):
        web = carrera(CARRERA_WEB, "WEB", 3)
        redes = carrera(CARRERA_REDES, "RED", 2)
        materia = Materia.objects.create(nombre="Redes", codigo="REDESX")
        MateriaEnCarrera.objects.create(materia=materia, carrera=web, anio=2)
        MateriaEnCarrera.objects.create(materia=materia, carrera=redes, anio=1)

        self.assertEqual(materia.anio_referencia, 1)

    def test_anio_referencia_es_none_sin_carreras(self):
        materia = Materia.objects.create(nombre="Suelta", codigo="SUELTA")
        self.assertIsNone(materia.anio_referencia)

    def test_anio_mostrado_usa_la_carrera_del_apunte(self):
        web = carrera(CARRERA_WEB, "WEB", 3)
        MateriaEnCarrera.objects.create(materia=self.materia, carrera=web, anio=1)
        apunte = Apunte.objects.create(
            titulo="De web",
            descripcion="Desc",
            archivo=archivo_pdf("web.pdf"),
            usuario=self.user,
            materia=self.materia,
            carrera=web,
        )

        self.assertEqual(apunte.anio_mostrado, 1)

    def test_anio_mostrado_cae_al_de_referencia_sin_carrera(self):
        apunte = Apunte.objects.create(
            titulo="Sin carrera",
            descripcion="Desc",
            archivo=archivo_pdf("sin.pdf"),
            usuario=self.user,
            materia=self.materia,
        )

        self.assertEqual(apunte.anio_mostrado, 3)


class ArchivoAdjuntoTests(DatosDePruebaMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.adjunto = ArchivoApunte.objects.create(
            apunte=self.apunte,
            titulo_archivo="Parte 2",
            archivo=archivo_pdf("parte2.pdf"),
        )

    def test_la_descarga_requiere_sesion(self):
        response = self.client.get(
            reverse("archivo_descargar", kwargs={"pk": self.adjunto.pk})
        )
        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('archivo_descargar', kwargs={'pk': self.adjunto.pk})}",
        )

    def test_autenticado_descarga_el_adjunto(self):
        self.client.force_login(self.user)
        response = self.client.get(
            reverse("archivo_descargar", kwargs={"pk": self.adjunto.pk})
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("parte2.pdf", response["Content-Disposition"])
        response.close()

    def test_el_detalle_autenticado_lista_los_adjuntos(self):
        self.client.force_login(self.user)
        response = self.client.get(self.apunte.get_absolute_url())
        self.assertContains(response, "Parte 2")

    def test_el_detalle_anonimo_no_muestra_los_adjuntos(self):
        response = self.client.get(self.apunte.get_absolute_url())
        self.assertNotContains(response, "Parte 2")


class ColeccionTests(DatosDePruebaMixin, TestCase):
    def test_crear_coleccion_asigna_al_usuario(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("coleccion_nueva"),
            {"titulo": "Finales", "descripcion": "", "es_publico": "on"},
        )

        coleccion = Coleccion.objects.get(titulo="Finales")
        self.assertEqual(coleccion.usuario, self.user)
        self.assertRedirects(
            response, reverse("coleccion_detail", kwargs={"pk": coleccion.pk})
        )

    def test_crear_coleccion_requiere_sesion(self):
        response = self.client.get(reverse("coleccion_nueva"))
        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('coleccion_nueva')}",
        )

    def test_alternar_agrega_y_quita(self):
        coleccion = Coleccion.objects.create(titulo="C", usuario=self.user)
        url = reverse(
            "coleccion_alternar_apunte",
            kwargs={"pk": coleccion.pk, "apunte_pk": self.apunte.pk},
        )
        self.client.force_login(self.user)

        self.client.post(url)
        self.assertTrue(coleccion.apuntes.filter(pk=self.apunte.pk).exists())

        self.client.post(url)
        self.assertFalse(coleccion.apuntes.filter(pk=self.apunte.pk).exists())

    def test_solo_el_duenio_puede_alternar(self):
        coleccion = Coleccion.objects.create(titulo="C", usuario=self.user)
        otro = UsuarioCustom.objects.create_user(
            username="otro", password="Clave-segura-123"
        )
        self.client.force_login(otro)
        response = self.client.post(
            reverse(
                "coleccion_alternar_apunte",
                kwargs={"pk": coleccion.pk, "apunte_pk": self.apunte.pk},
            )
        )
        self.assertEqual(response.status_code, 404)

    def test_coleccion_publica_visible_por_anonimo(self):
        coleccion = Coleccion.objects.create(
            titulo="Pública", usuario=self.user, es_publico=True
        )
        response = self.client.get(
            reverse("coleccion_detail", kwargs={"pk": coleccion.pk})
        )
        self.assertEqual(response.status_code, 200)

    def test_coleccion_privada_404_para_tercero(self):
        coleccion = Coleccion.objects.create(
            titulo="Privada", usuario=self.user, es_publico=False
        )
        otro = UsuarioCustom.objects.create_user(
            username="otro", password="Clave-segura-123"
        )
        self.client.force_login(otro)
        response = self.client.get(
            reverse("coleccion_detail", kwargs={"pk": coleccion.pk})
        )
        self.assertEqual(response.status_code, 404)

    def test_la_lista_solo_muestra_las_propias(self):
        Coleccion.objects.create(titulo="Mía", usuario=self.user)
        otro = UsuarioCustom.objects.create_user(
            username="otro", password="Clave-segura-123"
        )
        Coleccion.objects.create(titulo="Ajena", usuario=otro)

        self.client.force_login(self.user)
        response = self.client.get(reverse("colecciones"))

        self.assertContains(response, "Mía")
        self.assertNotContains(response, "Ajena")

    def test_borrar_coleccion_solo_el_duenio(self):
        coleccion = Coleccion.objects.create(titulo="C", usuario=self.user)
        otro = UsuarioCustom.objects.create_user(
            username="otro", password="Clave-segura-123"
        )
        self.client.force_login(otro)
        response = self.client.post(
            reverse("coleccion_borrar", kwargs={"pk": coleccion.pk})
        )
        self.assertEqual(response.status_code, 404)
        self.assertTrue(Coleccion.objects.filter(pk=coleccion.pk).exists())


class ColeccionExplorarTests(DatosDePruebaMixin, TestCase):
    def test_estado_vacio_invita_a_crear_una_coleccion_o_iniciar_sesion(self):
        anonimo = self.client.get(reverse("colecciones_explorar"))
        self.assertContains(anonimo, "Todavía no hay colecciones públicas")
        self.assertContains(
            anonimo,
            f'href="{reverse("login")}?next={reverse("coleccion_nueva")}"',
        )

        self.client.force_login(self.user)
        autenticado = self.client.get(reverse("colecciones_explorar"))
        self.assertContains(autenticado, "Crear una colección")
        self.assertContains(autenticado, reverse("coleccion_nueva"))

    def test_estado_vacio_de_busqueda_ofrece_limpiar(self):
        response = self.client.get(
            reverse("colecciones_explorar"), {"q": "sin coincidencias"}
        )

        self.assertContains(response, "No encontramos colecciones")
        self.assertContains(response, "Limpiar búsqueda")
        self.assertNotContains(response, "Crear una colección")

    def test_solo_el_duenio_ve_las_acciones_de_gestion(self):
        coleccion = Coleccion.objects.create(
            titulo="Colección pública", usuario=self.user, es_publico=True
        )
        coleccion.apuntes.add(self.apunte)
        url = reverse("colecciones_explorar")

        anonimo = self.client.get(url)
        self.assertContains(anonimo, "Ver")
        self.assertContains(anonimo, "Copiar enlace")
        self.assertNotContains(anonimo, "Subir apunte a la colección")
        self.assertNotContains(anonimo, "Editar")
        self.assertNotContains(anonimo, "Eliminar")

        otro = UsuarioCustom.objects.create_user(
            username="otro", password="clave-segura-123"
        )
        self.client.force_login(otro)
        visitante = self.client.get(url)
        self.assertNotContains(visitante, "Subir apunte a la colección")
        self.assertNotContains(visitante, "Editar")
        self.assertNotContains(visitante, "Eliminar")

        self.client.force_login(self.user)
        dueno = self.client.get(url)
        self.assertContains(dueno, "Subir apunte a la colección")
        self.assertContains(dueno, "Editar")
        self.assertContains(dueno, "Eliminar")

    def test_muestra_solo_materias_y_apuntes_publicos_de_la_coleccion(self):
        coleccion = Coleccion.objects.create(
            titulo="Colección pública", usuario=self.user, es_publico=True
        )
        coleccion.apuntes.add(self.apunte)
        materia_privada = Materia.objects.create(
            nombre="Materia privada", codigo="PRIV"
        )
        apunte_privado = Apunte.objects.create(
            titulo="Apunte privado",
            descripcion="No debe filtrarse en explorar.",
            archivo=archivo_pdf("privado.pdf"),
            usuario=self.user,
            materia=materia_privada,
            es_publico=False,
        )
        coleccion.apuntes.add(apunte_privado)

        response = self.client.get(reverse("colecciones_explorar"))

        self.assertContains(response, "Programación")
        self.assertNotContains(response, "Materia privada")
        self.assertContains(response, "1 apunte")
        self.assertNotContains(response, "2 apuntes")


class FiltroPrivadoTests(DatosDePruebaMixin, TestCase):
    """El checkbox "Solo privados" del panel de filtros."""

    def setUp(self):
        super().setUp()
        self.privado = Apunte.objects.create(
            titulo="Notas privadas",
            descripcion="Solo para mi",
            archivo=archivo_pdf("privado.pdf"),
            usuario=self.user,
            materia=self.materia,
            carrera=self.carrera,
            es_publico=False,
        )

    def test_home_filtra_solo_privados(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("home"), {"privado": "1"})

        self.assertContains(response, "Notas privadas")
        # El apunte publico de base (self.apunte) no debe aparecer.
        self.assertNotContains(response, "Introducción a Django")

    def test_mis_apuntes_filtra_solo_privados(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("mis_apuntes"), {"privado": "1"})

        self.assertContains(response, "Notas privadas")
        self.assertNotContains(response, "Introducción a Django")

    def test_anonimo_no_ve_privados_ni_con_el_filtro(self):
        response = self.client.get(reverse("home"), {"privado": "1"})

        self.assertNotContains(response, "Notas privadas")


class ArchivosDinamicosTests(DatosDePruebaMixin, TestCase):
    """La formset de archivos extra acepta varias filas y ofrece el boton JS."""

    def test_upload_crea_varios_archivos_adicionales(self):
        self.client.force_login(self.user)

        self.client.post(
            reverse("apunte_nuevo"),
            {
                "titulo": "Material completo",
                "descripcion": "Varias partes",
                "archivo": archivo_pdf("principal.pdf"),
                "materia": self.materia.pk,
                "url_youtube": "",
                "es_publico": "on",
                "archivos-TOTAL_FORMS": "2",
                "archivos-INITIAL_FORMS": "0",
                "archivos-MIN_NUM_FORMS": "0",
                "archivos-MAX_NUM_FORMS": "1000",
                "archivos-0-titulo_archivo": "Parte 1",
                "archivos-0-archivo": archivo_pdf("parte1.pdf"),
                "archivos-1-titulo_archivo": "Parte 2",
                "archivos-1-archivo": archivo_pdf("parte2.pdf"),
            },
        )

        apunte = Apunte.objects.get(titulo="Material completo")
        self.assertEqual(apunte.archivos_adicionales.count(), 2)

    def test_la_plantilla_ofrece_agregar_archivos_sin_recargar(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("apunte_nuevo"))

        self.assertContains(response, 'data-formset-add="archivos"')
        self.assertContains(response, 'id="archivos-vacio"')
        # El empty_form se renderiza con el placeholder que el JS reemplaza.
        self.assertContains(response, "__prefix__")


class ColeccionesPickerTests(DatosDePruebaMixin, TestCase):
    """El picker de colecciones del formulario de alta de apuntes."""

    def test_upload_agrega_a_las_colecciones_elegidas(self):
        coleccion = Coleccion.objects.create(titulo="Finales", usuario=self.user)
        self.client.force_login(self.user)

        self.client.post(
            reverse("apunte_nuevo"),
            {
                "titulo": "Con coleccion",
                "descripcion": "Notas",
                "archivo": archivo_pdf("elegida.pdf"),
                "materia": self.materia.pk,
                "url_youtube": "",
                "es_publico": "on",
                "colecciones": [coleccion.pk],
            },
        )

        apunte = Apunte.objects.get(titulo="Con coleccion")
        self.assertTrue(coleccion.apuntes.filter(pk=apunte.pk).exists())

    def test_el_picker_no_ofrece_ni_acepta_colecciones_ajenas(self):
        otro = UsuarioCustom.objects.create_user(
            username="otro", password="Clave-segura-123"
        )
        ajena = Coleccion.objects.create(titulo="Coleccion ajena", usuario=otro)
        self.client.force_login(self.user)

        formulario = self.client.get(reverse("apunte_nuevo"))
        self.assertNotContains(formulario, "Coleccion ajena")

        # Forzarla por POST invalida el formulario: no se crea el apunte.
        response = self.client.post(
            reverse("apunte_nuevo"),
            {
                "titulo": "Forzado",
                "descripcion": "Notas",
                "archivo": archivo_pdf("forzado.pdf"),
                "materia": self.materia.pk,
                "url_youtube": "",
                "es_publico": "on",
                "colecciones": [ajena.pk],
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Apunte.objects.filter(titulo="Forzado").exists())
        self.assertFalse(ajena.apuntes.exists())

    def test_editar_no_muestra_el_picker(self):
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("apunte_editar", kwargs={"pk": self.apunte.pk})
        )

        self.assertNotContains(response, 'name="colecciones"')


class PerfilPropioTests(DatosDePruebaMixin, TestCase):
    """El perfil propio lista los apuntes con su visibilidad."""

    def test_lista_apuntes_propios_con_badge_de_privado(self):
        Apunte.objects.create(
            titulo="Notas privadas",
            descripcion="Solo para mi",
            archivo=archivo_pdf("privado.pdf"),
            usuario=self.user,
            materia=self.materia,
            carrera=self.carrera,
            es_publico=False,
        )
        self.client.force_login(self.user)

        response = self.client.get(reverse("perfil"))

        self.assertContains(response, "Introducción a Django")
        self.assertContains(response, "Notas privadas")
        self.assertContains(response, "Privado")
        self.assertEqual(response.context["total_privados"], 1)

    def test_pagina_los_apuntes_propios(self):
        for indice in range(12):
            Apunte.objects.create(
                titulo=f"Extra {indice}",
                archivo=archivo_pdf(f"extra-{indice}.pdf"),
                usuario=self.user,
                materia=self.materia,
            )
        self.client.force_login(self.user)

        response = self.client.get(reverse("perfil"))

        self.assertEqual(response.context["total_apuntes"], 13)
        self.assertEqual(len(response.context["apuntes"]), 12)

        response = self.client.get(reverse("perfil"), {"page": 2})

        self.assertEqual(len(response.context["apuntes"]), 1)

    def test_colecciones_separan_publicas_y_privadas(self):
        Coleccion.objects.create(titulo="Publica X", usuario=self.user, es_publico=True)
        Coleccion.objects.create(titulo="Privada Y", usuario=self.user, es_publico=False)
        self.client.force_login(self.user)

        response = self.client.get(reverse("colecciones"))

        self.assertContains(response, "Publica X")
        self.assertContains(response, "Privada Y")
        self.assertEqual(len(response.context["colecciones_publicas"]), 1)
        self.assertEqual(len(response.context["colecciones_privadas"]), 1)


class PerfilEditarFotoTests(DatosDePruebaMixin, TestCase):
    """La foto de perfil se puede eliminar para volver al avatar de DiceBear."""

    def _datos_perfil(self, **extra):
        datos = {
            "first_name": "Ana",
            "last_name": "Perez",
            "email": "ana@example.com",
            "carrera": CARRERA_LICENCIATURA,
            "biografia": "Estudiante.",
        }
        datos.update(extra)
        return datos

    def _poner_foto(self, nombre="perfil.png"):
        """Sube una foto de perfil al usuario de prueba y devuelve su nombre."""
        self.user.foto_perfil = archivo_png(nombre)
        self.user.save()
        return self.user.foto_perfil.name

    def test_eliminar_la_foto_vuelve_al_avatar_por_defecto(self):
        nombre_viejo = self._poner_foto()
        storage = self.user.foto_perfil.storage
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("perfil_editar"), self._datos_perfil(eliminar_foto="on")
        )

        self.assertRedirects(response, reverse("perfil"))
        self.user.refresh_from_db()
        self.assertFalse(self.user.foto_perfil)
        self.assertTrue(
            self.user.get_avatar_url.startswith("https://api.dicebear.com")
        )
        self.assertFalse(storage.exists(nombre_viejo))

    def test_la_opcion_de_eliminar_solo_aparece_si_hay_foto(self):
        self.client.force_login(self.user)
        sin_foto = self.client.get(reverse("perfil_editar"))
        self.assertNotContains(sin_foto, "Eliminar foto")

        self._poner_foto()
        con_foto = self.client.get(reverse("perfil_editar"))
        self.assertContains(con_foto, "Eliminar foto")

    def test_subir_una_foto_nueva_reemplaza_y_borra_la_vieja(self):
        nombre_viejo = self._poner_foto("vieja.png")
        storage = self.user.foto_perfil.storage
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("perfil_editar"),
            self._datos_perfil(foto_perfil=archivo_png("nueva.png")),
        )

        self.assertRedirects(response, reverse("perfil"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.foto_perfil)
        self.assertNotEqual(self.user.foto_perfil.name, nombre_viejo)
        self.assertFalse(storage.exists(nombre_viejo))

    def test_con_foto_nueva_el_checkbox_no_la_borra(self):
        self._poner_foto("vieja.png")
        self.client.force_login(self.user)

        self.client.post(
            reverse("perfil_editar"),
            self._datos_perfil(
                eliminar_foto="on", foto_perfil=archivo_png("nueva.png")
            ),
        )

        self.user.refresh_from_db()
        self.assertTrue(self.user.foto_perfil)


class SubirApunteAColeccionTests(DatosDePruebaMixin, TestCase):
    """Desde una coleccion se puede subir un apunte que queda guardado ahi."""

    def setUp(self):
        super().setUp()
        self.coleccion = Coleccion.objects.create(
            titulo="Parciales", usuario=self.user
        )

    def _datos_apunte(self, **extra):
        datos = {
            "titulo": "Apunte desde coleccion",
            "descripcion": "Notas",
            "archivo": archivo_pdf("desde-coleccion.pdf"),
            "materia": self.materia.pk,
            "url_youtube": "",
            "es_publico": "on",
            "colecciones": [self.coleccion.pk],
        }
        datos.update(extra)
        return datos

    def test_el_boton_aparece_en_la_tarjeta_y_en_el_detalle(self):
        self.client.force_login(self.user)
        destino = reverse("coleccion_detail", kwargs={"pk": self.coleccion.pk})
        esperado = f"?coleccion={self.coleccion.pk}&next={destino}"

        listado = self.client.get(reverse("colecciones"))
        self.assertContains(listado, "Subir apunte a la colección")
        self.assertContains(listado, esperado)

        detalle = self.client.get(destino)
        self.assertContains(detalle, "Subir apunte")
        self.assertContains(detalle, esperado)

    def test_apunte_nuevo_precarga_la_coleccion_del_parametro(self):
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("apunte_nuevo"), {"coleccion": self.coleccion.pk}
        )

        form = response.context["form"]
        self.assertEqual(
            [str(pk) for pk in form["colecciones"].value()],
            [str(self.coleccion.pk)],
        )
        self.assertEqual(response.context["coleccion_destino"], self.coleccion)
        self.assertContains(response, "Se guardará en la colección")

    def test_apunte_nuevo_ignora_coleccion_ajena(self):
        otro = UsuarioCustom.objects.create_user(
            username="otro", password="Clave-segura-123"
        )
        ajena = Coleccion.objects.create(titulo="Ajena", usuario=otro)
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("apunte_nuevo"), {"coleccion": ajena.pk}
        )

        self.assertNotIn(
            ajena.pk, response.context["form"]["colecciones"].value() or []
        )
        self.assertIsNone(response.context["coleccion_destino"])

    def test_publicar_vuelve_a_la_coleccion_y_se_agrega_el_apunte(self):
        self.client.force_login(self.user)
        destino = reverse("coleccion_detail", kwargs={"pk": self.coleccion.pk})
        url = reverse("apunte_nuevo")

        response = self.client.post(
            f"{url}?coleccion={self.coleccion.pk}&next={destino}",
            self._datos_apunte(),
        )

        self.assertRedirects(response, destino)
        apunte = Apunte.objects.get(titulo="Apunte desde coleccion")
        self.assertTrue(self.coleccion.apuntes.filter(pk=apunte.pk).exists())

    def test_next_inseguro_se_ignora_y_va_al_apunte(self):
        self.client.force_login(self.user)

        response = self.client.post(
            f"{reverse('apunte_nuevo')}?coleccion={self.coleccion.pk}&next=https://evil.com/",
            self._datos_apunte(),
        )

        apunte = Apunte.objects.get(titulo="Apunte desde coleccion")
        self.assertRedirects(response, apunte.get_absolute_url())


class ReporteTests(DatosDePruebaMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.otro = UsuarioCustom.objects.create_user(
            username="otro", password="Clave-segura-123"
        )

    def test_requiere_sesion(self):
        url = reverse("reporte_nuevo", kwargs={"tipo": "apunte", "pk": self.apunte.pk})
        response = self.client.get(url)
        self.assertRedirects(response, f"{reverse('login')}?next={url}")

    def test_reporte_de_apunte(self):
        self.client.force_login(self.otro)
        response = self.client.post(
            reverse("reporte_nuevo", kwargs={"tipo": "apunte", "pk": self.apunte.pk}),
            {"motivo": Reporte.Motivos.SPAM, "detalle": "promo"},
        )

        self.assertRedirects(response, self.apunte.get_absolute_url())
        reporte = Reporte.objects.get(reportante=self.otro)
        self.assertEqual(reporte.elemento, Reporte.Elementos.APUNTE)
        self.assertEqual(reporte.apunte, self.apunte)
        self.assertIsNone(reporte.comentario)
        self.assertEqual(reporte.estado, Reporte.Estados.PENDIENTE)

    def test_no_permite_reportar_dos_veces_el_mismo_apunte(self):
        self.client.force_login(self.otro)
        url = reverse("reporte_nuevo", kwargs={"tipo": "apunte", "pk": self.apunte.pk})
        self.client.post(url, {"motivo": Reporte.Motivos.SPAM})

        self.client.post(url, {"motivo": Reporte.Motivos.OFENSIVO})

        self.assertEqual(
            Reporte.objects.filter(reportante=self.otro, apunte=self.apunte).count(),
            1,
        )

    def test_reporte_de_comentario(self):
        comentario = CalificacionComentario.objects.create(
            apunte=self.apunte, usuario=self.user, puntuacion=5, comentario="ok"
        )
        self.client.force_login(self.otro)
        self.client.post(
            reverse(
                "reporte_nuevo",
                kwargs={"tipo": "comentario", "pk": comentario.pk},
            ),
            {"motivo": Reporte.Motivos.OFENSIVO},
        )

        reporte = Reporte.objects.get(reportante=self.otro)
        self.assertEqual(reporte.elemento, Reporte.Elementos.COMENTARIO)
        self.assertEqual(reporte.comentario, comentario)
        self.assertIsNone(reporte.apunte)

    def test_pagina_los_reportes_propios(self):
        for _ in range(13):
            Reporte.objects.create(
                elemento=Reporte.Elementos.APUNTE,
                apunte=self.apunte,
                reportante=self.user,
                motivo=Reporte.Motivos.SPAM,
            )
        self.client.force_login(self.user)

        response = self.client.get(reverse("reportes"))

        self.assertEqual(response.context["paginator"].count, 13)
        self.assertEqual(len(response.context["reportes"]), 12)

        response = self.client.get(reverse("reportes"), {"page": 2})

        self.assertEqual(len(response.context["reportes"]), 1)

    def test_la_lista_muestra_solo_los_propios(self):
        Reporte.objects.create(
            elemento=Reporte.Elementos.APUNTE,
            apunte=self.apunte,
            reportante=self.otro,
            motivo=Reporte.Motivos.SPAM,
        )
        self.client.force_login(self.user)
        response = self.client.get(reverse("reportes"))

        self.assertEqual(len(response.context["reportes"]), 0)


class ComentarioAutorTests(DatosDePruebaMixin, TestCase):
    """El autor del comentario puede editarlo y borrarlo; nadie mas."""

    def setUp(self):
        super().setUp()
        self.otro = UsuarioCustom.objects.create_user(
            username="otro", password="Clave-segura-123"
        )
        self.comentario = CalificacionComentario.objects.create(
            apunte=self.apunte,
            usuario=self.otro,
            puntuacion=3,
            comentario="Comentario original",
        )

    def _url_editar(self):
        return reverse(
            "apunte_comentario_editar",
            kwargs={"apunte_pk": self.apunte.pk, "pk": self.comentario.pk},
        )

    def _url_borrar(self):
        return reverse(
            "apunte_comentario_borrar",
            kwargs={"apunte_pk": self.apunte.pk, "pk": self.comentario.pk},
        )

    def test_autor_edita_puntuacion_y_texto_y_se_marca_editado(self):
        self.client.force_login(self.otro)

        response = self.client.post(
            self._url_editar(),
            {"puntuacion": 5, "comentario": "Comentario actualizado"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.url, f"{self.apunte.get_absolute_url()}#comentarios"
        )
        self.comentario.refresh_from_db()
        self.assertEqual(self.comentario.puntuacion, 5)
        self.assertEqual(self.comentario.comentario, "Comentario actualizado")
        self.assertIsNotNone(self.comentario.fecha_edicion)

        detalle = self.client.get(self.apunte.get_absolute_url())
        self.assertContains(detalle, "Editado")

    def test_editar_sin_cambios_no_marca_la_fecha_de_edicion(self):
        self.client.force_login(self.otro)

        self.client.post(
            self._url_editar(),
            {"puntuacion": 3, "comentario": "Comentario original"},
        )

        self.comentario.refresh_from_db()
        self.assertIsNone(self.comentario.fecha_edicion)

    def test_tercero_no_puede_editar_ni_borrar(self):
        self.client.force_login(self.user)

        self.assertEqual(self.client.get(self._url_editar()).status_code, 404)
        self.assertEqual(
            self.client.post(
                self._url_editar(),
                {"puntuacion": 5, "comentario": "Hackeado"},
            ).status_code,
            404,
        )
        self.assertEqual(self.client.post(self._url_borrar()).status_code, 404)
        self.comentario.refresh_from_db()
        self.assertEqual(self.comentario.comentario, "Comentario original")

    def test_staff_tampoco_edita_comentarios_ajenos(self):
        staff = UsuarioCustom.objects.create_superuser(
            username="staff", email="staff@example.com", password="Clave-segura-123"
        )
        self.client.force_login(staff)

        self.assertEqual(self.client.get(self._url_editar()).status_code, 404)
        self.assertEqual(self.client.post(self._url_borrar()).status_code, 404)

    def test_anonimo_va_al_login(self):
        response = self.client.get(self._url_editar())

        self.assertRedirects(
            response, f"{reverse('login')}?next={self._url_editar()}"
        )

    def test_borrar_por_get_no_esta_permitido(self):
        self.client.force_login(self.otro)

        self.assertEqual(self.client.get(self._url_borrar()).status_code, 405)

    def test_autor_borra_el_comentario_y_sus_reportes(self):
        reporte = Reporte.objects.create(
            elemento=Reporte.Elementos.COMENTARIO,
            comentario=self.comentario,
            reportante=self.user,
            motivo=Reporte.Motivos.OFENSIVO,
        )
        self.client.force_login(self.otro)

        response = self.client.post(self._url_borrar())

        self.assertEqual(response.status_code, 302)
        self.assertFalse(
            CalificacionComentario.objects.filter(pk=self.comentario.pk).exists()
        )
        self.assertFalse(Reporte.objects.filter(pk=reporte.pk).exists())

    def test_no_puede_calificar_su_propio_apunte(self):
        self.client.force_login(self.user)
        url = reverse(
            "apunte_comentario_nuevo", kwargs={"apunte_pk": self.apunte.pk}
        )

        response = self.client.post(
            url, {"puntuacion": 5, "comentario": "Autocalificacion"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No podes calificar tu propio apunte.")
        self.assertFalse(
            CalificacionComentario.objects.filter(
                apunte=self.apunte, usuario=self.user
            ).exists()
        )

    def test_no_puede_comentar_un_apunte_privado_ajeno(self):
        privado = Apunte.objects.create(
            titulo="Privado ajeno",
            descripcion="Desc",
            archivo=archivo_pdf("privado.pdf"),
            usuario=self.user,
            materia=self.materia,
            es_publico=False,
        )
        url = reverse("apunte_comentario_nuevo", kwargs={"apunte_pk": privado.pk})
        self.client.force_login(self.otro)

        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(
            self.client.post(
                url, {"puntuacion": 4, "comentario": "No deberia poder"}
            ).status_code,
            404,
        )
        self.assertFalse(
            CalificacionComentario.objects.filter(apunte=privado).exists()
        )

    def test_los_botones_solo_aparecen_para_el_autor_del_comentario(self):
        self.client.force_login(self.otro)
        detalle = self.client.get(self.apunte.get_absolute_url())
        self.assertContains(detalle, self._url_editar())
        self.assertContains(detalle, self._url_borrar())

        self.client.force_login(self.user)
        detalle = self.client.get(self.apunte.get_absolute_url())
        self.assertNotContains(detalle, self._url_editar())
        self.assertNotContains(detalle, self._url_borrar())


class PerfilPublicoTests(DatosDePruebaMixin, TestCase):
    def test_pagina_los_apuntes_publicados(self):
        for indice in range(12):
            Apunte.objects.create(
                titulo=f"Publico {indice}",
                archivo=archivo_pdf(f"publico-{indice}.pdf"),
                usuario=self.user,
                materia=self.materia,
            )

        response = self.client.get(
            reverse("perfil_publico", kwargs={"username": self.user.username})
        )

        self.assertEqual(response.context["total_apuntes"], 13)
        self.assertEqual(len(response.context["apuntes"]), 12)

        response = self.client.get(
            reverse("perfil_publico", kwargs={"username": self.user.username}),
            {"page": 2},
        )

        self.assertEqual(len(response.context["apuntes"]), 1)

    def test_visible_por_anonimo_con_sus_apuntes(self):
        response = self.client.get(
            reverse("perfil_publico", kwargs={"username": self.user.username})
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Introducción a Django")

    def test_no_muestra_apuntes_privados(self):
        Apunte.objects.create(
            titulo="Privado oculto",
            descripcion="Desc",
            archivo=archivo_pdf("priv.pdf"),
            usuario=self.user,
            materia=self.materia,
            es_publico=False,
        )

        response = self.client.get(
            reverse("perfil_publico", kwargs={"username": self.user.username})
        )

        self.assertNotContains(response, "Privado oculto")

    def test_usuario_inexistente_da_404(self):
        response = self.client.get(
            reverse("perfil_publico", kwargs={"username": "nadie"})
        )
        self.assertEqual(response.status_code, 404)


class PreviewTests(DatosDePruebaMixin, TestCase):
    def test_icono_segun_extension(self):
        self.assertEqual(icono_para_extension("apunte.pdf"), "bi-file-earmark-pdf")
        self.assertEqual(icono_para_extension("nota.docx"), "bi-file-earmark-word")
        self.assertEqual(icono_para_extension("planilla.xlsx"), "bi-file-earmark-excel")
        self.assertEqual(icono_para_extension("algo.zzz"), "bi-file-earmark")

    def test_genera_preview_de_una_imagen(self):
        apunte = Apunte.objects.create(
            titulo="Con imagen",
            descripcion="Desc",
            archivo=archivo_png("foto.png"),
            usuario=self.user,
            materia=self.materia,
        )

        self.assertTrue(generar_preview(apunte))
        apunte.save(update_fields=["preview_pdf"])
        self.assertTrue(apunte.preview_pdf)
        self.assertIsNotNone(preview_bytes(apunte))

    def test_no_genera_preview_de_un_formato_sin_miniatura(self):
        apunte = Apunte.objects.create(
            titulo="Texto",
            descripcion="Desc",
            archivo=SimpleUploadedFile("notas.txt", b"hola", content_type="text/plain"),
            usuario=self.user,
            materia=self.materia,
        )

        self.assertFalse(generar_preview(apunte))
        self.assertFalse(apunte.preview_pdf)


class BusquedaAcademicaTests(SimpleTestCase):
    """Normalizacion de resultados, sin tocar la red: se mockea _pedir."""

    def test_normaliza_un_documento_de_openlibrary(self):
        doc = {
            "title": "Introduction to Algorithms",
            "author_name": ["Cormen", "Leiserson", "Rivest", "Stein"],
            "first_publish_year": 2009,
            "key": "/works/OL123W",
            "public_scan_b": True,
            "ia": ["introalgorithms00corm"],
        }

        resultado = busqueda_academica._normalizar_openlibrary(doc)

        self.assertEqual(resultado["titulo"], "Introduction to Algorithms")
        self.assertEqual(resultado["autores"], "Cormen, Leiserson, Rivest et al.")
        self.assertEqual(resultado["anio"], 2009)
        self.assertEqual(resultado["doi_url"], "https://openlibrary.org/works/OL123W")
        self.assertEqual(
            resultado["pdf_url"], "https://archive.org/details/introalgorithms00corm"
        )
        self.assertEqual(resultado["fuente"], "OpenLibrary")

    def test_openlibrary_sin_titulo_se_descarta(self):
        self.assertIsNone(busqueda_academica._normalizar_openlibrary({"key": "/x"}))

    def test_openlibrary_sin_escaneo_publico_no_ofrece_pdf(self):
        resultado = busqueda_academica._normalizar_openlibrary(
            {"title": "Prestable", "key": "/works/OL9W"}
        )
        self.assertEqual(resultado["pdf_url"], "")

    def test_buscar_incluye_resultados_de_openlibrary(self):
        def pedir_falso(url, cabeceras=None):
            if "openlibrary.org" in url:
                return {"docs": [{"title": "Libro", "key": "/works/OL1W"}]}
            return {"results": []}

        with mock.patch.object(busqueda_academica, "_pedir", side_effect=pedir_falso):
            resultados = busqueda_academica.buscar("algoritmos")

        self.assertTrue(any(r["fuente"] == "OpenLibrary" for r in resultados))

    def test_buscar_sin_termino_no_consulta_nada(self):
        with mock.patch.object(busqueda_academica, "_pedir") as pedir:
            self.assertEqual(busqueda_academica.buscar("   "), [])
        pedir.assert_not_called()


class BuscarAcademicoViewTests(TestCase):
    def test_devuelve_json_con_los_resultados(self):
        with mock.patch(
            "core.views.buscar_academico", return_value=[{"titulo": "x"}]
        ):
            response = self.client.get(reverse("buscar_academico"), {"q": "algo"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"resultados": [{"titulo": "x"}]})

    def test_sin_termino_devuelve_lista_vacia(self):
        response = self.client.get(reverse("buscar_academico"))

        self.assertEqual(response.json(), {"resultados": []})


class CargarDatosInicialesTests(TestCase):
    def test_carga_materias_carreras_y_enlaces_de_forma_idempotente(self):
        salida = StringIO()

        call_command("cargar_datos_iniciales", stdout=salida)

        self.assertGreater(Materia.objects.count(), 0)
        self.assertIn("Enlaces materia-carrera cargados", salida.getvalue())
        self.assertEqual(Carrera.objects.count(), 3)
        self.assertGreater(MateriaEnCarrera.objects.count(), 0)

        # Correrlo de nuevo no debe duplicar nada.
        total_materias = Materia.objects.count()
        total_enlaces = MateriaEnCarrera.objects.count()
        call_command("cargar_datos_iniciales", stdout=StringIO())

        self.assertEqual(Materia.objects.count(), total_materias)
        self.assertEqual(MateriaEnCarrera.objects.count(), total_enlaces)

    def test_actualiza_una_materia_existente_sin_duplicar(self):
        Materia.objects.create(nombre="Viejo", codigo="POO3")

        call_command("cargar_datos_iniciales", stdout=StringIO())

        materia = Materia.objects.get(codigo="POO3")
        self.assertNotEqual(materia.nombre, "Viejo")
        self.assertEqual(Materia.objects.filter(codigo="POO3").count(), 1)

    def test_carga_las_tres_carreras_del_plan(self):
        call_command("cargar_datos_iniciales", stdout=StringIO())

        nombres = set(Carrera.objects.values_list("nombre", flat=True))
        self.assertEqual(
            nombres, {CARRERA_LICENCIATURA, CARRERA_REDES, CARRERA_WEB}
        )


class GenerarIconosTests(TestCase):
    def test_command_writes_all_icons(self):
        iconos = Path(settings.STATICFILES_DIRS[0]) / "icons"
        for nombre in (
            "icon-192.png",
            "icon-512.png",
            "apple-touch-icon.png",
            "icon-maskable-512.png",
            "favicon-32.png",
        ):
            self.assertTrue((iconos / nombre).exists(), nombre)

        manifest = json.loads(
            (Path(settings.STATICFILES_DIRS[0]) / "manifest.json").read_text(
                encoding="utf-8"
            )
        )
        for entrada in manifest["icons"]:
            self.assertTrue(
                (Path(settings.STATICFILES_DIRS[0]) / entrada["src"].removeprefix("/static/")).exists(),
                entrada["src"],
            )


class FiltroYoutubeTests(TestCase):
    def render(self, url):
        plantilla = Template(
            "{% load apuntes_extras %}{{ url|youtube_embed|default:'' }}"
        )
        return plantilla.render(Context({"url": url}))

    def test_supported_urls_return_nocookie_embed(self):
        self.assertEqual(
            self.render("https://www.youtube.com/watch?v=abcdefghijk"),
            "https://www.youtube-nocookie.com/embed/abcdefghijk",
        )
        self.assertEqual(
            self.render("https://youtu.be/abcdefghijk"),
            "https://www.youtube-nocookie.com/embed/abcdefghijk",
        )
        self.assertEqual(
            self.render("https://www.youtube.com/embed/abcdefghijk"),
            "https://www.youtube-nocookie.com/embed/abcdefghijk",
        )

    def test_unsupported_urls_return_empty(self):
        self.assertEqual(self.render("https://vimeo.com/123456789"), "")
        self.assertEqual(self.render("https://youtube.com/watch?v=corto"), "")
        self.assertEqual(self.render(""), "")
        self.assertEqual(self.render(None), "")


class FiltrosArchivoTests(TestCase):
    def render(self, texto):
        plantilla = Template("{% load apuntes_extras %}" + texto)
        return plantilla.render(Context({}))

    def test_icono_archivo(self):
        self.assertEqual(self.render("{{ 'a.pdf'|icono_archivo }}"), "bi-file-earmark-pdf")
        self.assertEqual(self.render("{{ 'a.txt'|icono_archivo }}"), "bi-file-earmark-text")

    def test_extension_archivo(self):
        self.assertEqual(self.render("{{ 'Apunte.PDF'|extension_archivo }}"), "pdf")

    def test_puede_previsualizar(self):
        self.assertEqual(self.render("{{ 'a.pdf'|puede_previsualizar }}"), "True")
        self.assertEqual(self.render("{{ 'a.png'|puede_previsualizar }}"), "True")
        self.assertEqual(self.render("{{ 'a.docx'|puede_previsualizar }}"), "False")


class ValidadorUrlYoutubeTests(DatosDePruebaMixin, TestCase):
    """El formulario solo acepta URLs de las que se puede sacar un video."""

    def datos(self, url_youtube):
        # El archivo va en files=, no en data=: los FileField se leen de ahi.
        return {
            "titulo": "Apunte con video",
            "descripcion": "Descripcion del apunte.",
            "materia": self.materia.pk,
            "url_youtube": url_youtube,
            "es_publico": "on",
        }

    def construir(self, url_youtube):
        return ApunteForm(
            data=self.datos(url_youtube), files={"archivo": archivo_pdf()}
        )

    def test_acepta_urls_de_youtube_validas(self):
        for url in (
            "https://www.youtube.com/watch?v=abcdefghijk",
            "https://youtu.be/abcdefghijk",
            "https://www.youtube.com/embed/abcdefghijk",
        ):
            with self.subTest(url=url):
                form = self.construir(url)
                self.assertTrue(form.is_valid(), form.errors)

    def test_rechaza_dominios_no_permitidos(self):
        form = self.construir("https://vimeo.com/123456789")

        self.assertFalse(form.is_valid())
        self.assertIn("url_youtube", form.errors)

    def test_rechaza_youtube_con_id_invalido(self):
        form = self.construir("https://youtube.com/watch?v=corto")

        self.assertFalse(form.is_valid())
        self.assertIn("url_youtube", form.errors)

    def test_el_video_es_opcional(self):
        form = self.construir("")

        self.assertTrue(form.is_valid(), form.errors)


class AdminTests(TestCase):
    """El panel de Django tiene que estar operativo para el superusuario."""

    def test_superuser_gestiona_los_apuntes(self):
        admin_user = UsuarioCustom.objects.create_superuser(
            username="admin", email="admin@facultad.edu.ar", password="Clave-segura-123"
        )
        self.client.force_login(admin_user)

        response = self.client.get(reverse("admin:core_apunte_changelist"))

        self.assertEqual(response.status_code, 200)

    def test_usuario_normal_no_entra_al_admin(self):
        self.client.force_login(
            UsuarioCustom.objects.create_user(
                username="estudiante", password="Clave-segura-123"
            )
        )

        response = self.client.get(reverse("admin:core_apunte_changelist"))

        self.assertEqual(response.status_code, 302)

    def test_anonimo_no_entra_al_admin(self):
        response = self.client.get(reverse("admin:core_apunte_changelist"))

        self.assertEqual(response.status_code, 302)


class ValidadoresDeFotoTests(SimpleTestCase):
    def test_rechaza_una_foto_de_mas_de_5_mb(self):
        foto = SimpleUploadedFile(
            "foto.png",
            b"x" * (TAMANIO_MAXIMO_FOTO + 1),
            content_type="image/png",
        )

        with self.assertRaises(ValidationError):
            validar_tamanio_foto(foto)

    def test_acepta_una_foto_dentro_del_limite(self):
        foto = SimpleUploadedFile(
            "foto.png",
            b"x" * TAMANIO_MAXIMO_FOTO,
            content_type="image/png",
        )

        validar_tamanio_foto(foto)


class LimitesDeArchivosTests(DatosDePruebaMixin, TestCase):
    """Tope de 5 archivos totales y grabaciones de hasta 45 MB."""

    def _datos(self, titulo, total_formularios, **extra):
        datos = {
            "titulo": titulo,
            "descripcion": "Descripcion",
            "materia": self.materia.pk,
            "url_youtube": "",
            "es_publico": "on",
            "archivos-TOTAL_FORMS": str(total_formularios),
            "archivos-INITIAL_FORMS": "0",
            "archivos-MIN_NUM_FORMS": "0",
            "archivos-MAX_NUM_FORMS": "4",
        }
        datos.update(extra)
        return datos

    def _con_adjuntos(self, titulo, cantidad):
        datos = self._datos(
            titulo, cantidad, archivo=archivo_pdf("principal.pdf")
        )
        for indice in range(cantidad):
            datos[f"archivos-{indice}-titulo_archivo"] = f"Parte {indice + 1}"
            datos[f"archivos-{indice}-archivo"] = archivo_pdf(
                f"parte{indice + 1}.pdf"
            )
        return datos

    def test_acepta_cuatro_archivos_adicionales(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("apunte_nuevo"), self._con_adjuntos("Cuatro adjuntos", 4)
        )

        self.assertEqual(response.status_code, 302)
        apunte = Apunte.objects.get(titulo="Cuatro adjuntos")
        self.assertEqual(apunte.archivos_adicionales.count(), 4)

    def test_rechaza_un_quinto_adjunto_sin_crear_el_apunte(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("apunte_nuevo"), self._con_adjuntos("Cinco adjuntos", 5)
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "hasta 4 archivos adicionales")
        self.assertFalse(Apunte.objects.filter(titulo="Cinco adjuntos").exists())

    def test_editar_puede_borrar_uno_y_agregar_otro(self):
        adjunto = ArchivoApunte.objects.create(
            apunte=self.apunte,
            titulo_archivo="Parte vieja",
            archivo=archivo_pdf("vieja.pdf"),
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("apunte_editar", kwargs={"pk": self.apunte.pk}),
            {
                "titulo": self.apunte.titulo,
                "descripcion": self.apunte.descripcion,
                "materia": self.materia.pk,
                "url_youtube": "",
                "es_publico": "on",
                "archivos-TOTAL_FORMS": "2",
                "archivos-INITIAL_FORMS": "1",
                "archivos-MIN_NUM_FORMS": "0",
                "archivos-MAX_NUM_FORMS": "4",
                "archivos-0-id": adjunto.pk,
                "archivos-0-titulo_archivo": "Parte vieja",
                "archivos-0-DELETE": "on",
                "archivos-1-titulo_archivo": "Parte nueva",
                "archivos-1-archivo": archivo_pdf("nueva.pdf"),
            },
        )

        self.assertRedirects(response, reverse("mis_apuntes"))
        self.assertFalse(ArchivoApunte.objects.filter(pk=adjunto.pk).exists())
        self.assertEqual(self.apunte.archivos_adicionales.count(), 1)
        self.assertEqual(
            self.apunte.archivos_adicionales.first().titulo_archivo, "Parte nueva"
        )

    def test_acepta_una_grabacion_de_audio(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("apunte_nuevo"),
            self._datos(
                "Clase grabada", 0, archivo=archivo_grabacion("clase.mp3")
            ),
        )

        self.assertEqual(response.status_code, 302)
        apunte = Apunte.objects.get(titulo="Clase grabada")
        self.assertTrue(apunte.archivo.name.endswith(".mp3"))

    def test_acepta_una_grabacion_de_video_webm(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("apunte_nuevo"),
            self._datos(
                "Clase en video",
                0,
                archivo=archivo_grabacion("clase.webm", "video/webm"),
            ),
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            Apunte.objects.get(titulo="Clase en video").archivo.name.endswith(
                ".webm"
            )
        )

    def test_rechaza_una_grabacion_de_mas_de_45_mb(self):
        self.client.force_login(self.user)
        enorme = SimpleUploadedFile(
            "clase.mp3",
            b"ID3" + b"0" * TAMANIO_MAXIMO_GRABACION,
            content_type="audio/mpeg",
        )

        response = self.client.post(
            reverse("apunte_nuevo"),
            self._datos("Grabacion gigante", 0, archivo=enorme),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "supera el limite de 45 MB")
        self.assertFalse(
            Apunte.objects.filter(titulo="Grabacion gigante").exists()
        )

    def test_el_visor_sirve_el_audio_con_su_mime(self):
        self.client.force_login(self.user)
        self.client.post(
            reverse("apunte_nuevo"),
            self._datos(
                "Audio reproducible", 0, archivo=archivo_grabacion("clase.mp3")
            ),
        )
        apunte = Apunte.objects.get(titulo="Audio reproducible")

        response = self.client.get(
            reverse("apunte_visor", kwargs={"pk": apunte.pk})
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "audio/mpeg")
        response.close()

    def test_descargar_un_archivo_borrado_da_404(self):
        self.client.force_login(self.user)
        self.apunte.archivo.delete(save=False)

        response = self.client.get(
            reverse("apunte_descargar", kwargs={"pk": self.apunte.pk})
        )

        self.assertEqual(response.status_code, 404)

    def test_el_detalle_muestra_el_reproductor_de_audio(self):
        self.client.force_login(self.user)
        self.client.post(
            reverse("apunte_nuevo"),
            self._datos(
                "Audio con player", 0, archivo=archivo_grabacion("clase.mp3")
            ),
        )
        apunte = Apunte.objects.get(titulo="Audio con player")

        response = self.client.get(apunte.get_absolute_url())

        self.assertContains(response, "<audio controls")


class DescargasTests(DatosDePruebaMixin, TestCase):
    def test_el_archivo_principal_con_acentos_usa_rfc5987(self):
        self.apunte.archivo = archivo_pdf("Práctica 1.pdf")
        self.apunte.save(update_fields=["archivo"])
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("apunte_descargar", kwargs={"pk": self.apunte.pk})
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertIn("filename*=utf-8''", response["Content-Disposition"])
        response.close()

    def test_el_adjunto_con_acentos_usa_rfc5987(self):
        adjunto = ArchivoApunte.objects.create(
            apunte=self.apunte,
            titulo_archivo="Guia",
            archivo=archivo_pdf("Guía 2.pdf"),
        )
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("archivo_descargar", kwargs={"pk": adjunto.pk})
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("filename*=utf-8''", response["Content-Disposition"])
        response.close()

    def test_el_archivo_principal_requiere_sesion(self):
        response = self.client.get(
            reverse("apunte_descargar", kwargs={"pk": self.apunte.pk})
        )

        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('apunte_descargar', kwargs={'pk': self.apunte.pk})}",
        )


class DetalleUiTests(DatosDePruebaMixin, TestCase):
    def test_las_estrellas_del_promedio_se_llenan(self):
        CalificacionComentario.objects.create(
            apunte=self.apunte,
            usuario=self.user,
            puntuacion=4,
            comentario="Muy util",
        )
        self.client.force_login(self.user)

        response = self.client.get(self.apunte.get_absolute_url())

        html = response.content.decode()
        resumen = html.split('class="au-estrellas small mb-1"', 1)[1].split(
            "</div>", 1
        )[0]
        self.assertEqual(resumen.count("bi-star-fill"), 4)
        self.assertEqual(
            resumen.count('<i class="bi bi-star" aria-hidden="true"></i>'), 1
        )

    def test_el_detalle_trae_la_confirmacion_al_borrar(self):
        self.client.force_login(self.user)

        response = self.client.get(self.apunte.get_absolute_url())

        self.assertContains(response, "data-confirm=")

    def test_mis_apuntes_trae_la_confirmacion_al_borrar(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("mis_apuntes"))

        self.assertContains(response, "data-confirm=")

    def test_el_css_de_la_preview_no_deja_recuadro_de_fondo(self):
        css = (settings.BASE_DIR / "static" / "css" / "app.css").read_text(
            encoding="utf-8"
        )

        bloque = css.split(".au-media .au-preview-img {")[1].split("}")[0]
        self.assertIn("width: auto", bloque)
        self.assertIn("margin-inline: auto", bloque)
        self.assertNotIn("background-color", bloque)

    def test_el_js_copia_enlaces_y_confirma_borrados(self):
        js = (settings.BASE_DIR / "static" / "js" / "app.js").read_text(
            encoding="utf-8"
        )

        self.assertIn("data-copiar-enlace", js)
        self.assertIn("navigator.clipboard", js)
        self.assertIn("[data-confirm]", js)


class BusquedaColeccionesTests(DatosDePruebaMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.finales = Coleccion.objects.create(
            titulo="Finales de POO",
            descripcion="Parciales viejos",
            usuario=self.user,
        )
        self.redes = Coleccion.objects.create(
            titulo="Teoria de redes",
            descripcion="Apuntes de la materia",
            usuario=self.user,
        )
        self.client.force_login(self.user)

    def test_busca_por_titulo(self):
        response = self.client.get(reverse("colecciones") + "?q=poo")

        self.assertContains(response, "Finales de POO")
        self.assertNotContains(response, "Teoria de redes")

    def test_busca_por_descripcion(self):
        response = self.client.get(reverse("colecciones") + "?q=parciales")

        self.assertContains(response, "Finales de POO")
        self.assertNotContains(response, "Teoria de redes")

    def test_sin_resultados_muestra_un_mensaje(self):
        response = self.client.get(reverse("colecciones") + "?q=quimica")

        self.assertContains(response, "No encontramos colecciones")
        self.assertContains(response, "Limpiar búsqueda")

    def test_la_lista_y_el_detalle_ofrecen_copiar_enlace(self):
        response = self.client.get(reverse("colecciones"))
        self.assertContains(response, "data-copiar-enlace")

        response = self.client.get(
            reverse("coleccion_detail", kwargs={"pk": self.finales.pk})
        )
        self.assertContains(response, "data-copiar-enlace")


class RegistroEmailObligatorioTests(DatosDePruebaMixin, TestCase):
    def test_sin_email_no_se_crea_la_cuenta(self):
        response = self.client.post(
            reverse("registro"),
            {
                "username": "sinmail",
                "first_name": "Sin",
                "last_name": "Mail",
                "email": "",
                "carrera": self.carrera.pk,
                "password1": "Una-clave-segura-123",
                "password2": "Una-clave-segura-123",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(UsuarioCustom.objects.filter(username="sinmail").exists())


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
)
class RecuperacionPasswordTests(TestCase):
    def setUp(self):
        self.user = UsuarioCustom.objects.create_user(
            username="reset",
            email="reset@example.com",
            password="Clave-vieja-123",
        )

    def _enlace_de_recuperacion(self):
        self.client.post(
            reverse("password_reset"), {"email": self.user.email}
        )
        self.assertEqual(len(mail.outbox), 1)
        cuerpo = mail.outbox[0].body
        coincidencia = re.search(r"http://testserver(/recuperar/[^\s]+)", cuerpo)
        self.assertIsNotNone(coincidencia)
        return coincidencia.group(1)

    def test_envia_un_email_con_el_enlace(self):
        ruta = self._enlace_de_recuperacion()

        self.assertIn("/recuperar/", ruta)
        self.assertIn("Apuntes U", mail.outbox[0].subject)

    def test_el_formulario_de_recuperacion_usa_bootstrap(self):
        response = self.client.get(reverse("password_reset"))

        self.assertContains(response, 'class="form-control"')

    def test_el_enlace_permite_cambiar_la_password(self):
        ruta = self._enlace_de_recuperacion()

        response = self.client.get(ruta)
        self.assertEqual(response.status_code, 302)
        ruta_formulario = urlparse(response["Location"]).path

        response = self.client.get(ruta_formulario)
        self.assertContains(response, 'class="form-control"')

        response = self.client.post(
            ruta_formulario,
            {
                "new_password1": "Clave-nueva-456",
                "new_password2": "Clave-nueva-456",
            },
        )

        self.assertRedirects(response, "/recuperar/completo/")
        self.assertTrue(
            self.client.login(username="reset", password="Clave-nueva-456")
        )


class PreviewGrabacionesTests(DatosDePruebaMixin, TestCase):
    def test_iconos_de_grabaciones(self):
        self.assertEqual(
            icono_para_extension("clase.mp3"), "bi-file-earmark-music"
        )
        self.assertEqual(
            icono_para_extension("clase.mp4"), "bi-file-earmark-play"
        )
        self.assertEqual(
            icono_para_extension("clase.webm"), "bi-file-earmark-play"
        )


class HealthzTests(TestCase):
    def test_healthz_responde_ok(self):
        response = self.client.get(reverse("healthz"))

        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b"")

    def test_healthz_acepta_head(self):
        response = self.client.head(reverse("healthz"))

        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b"")


class FotoPerfilTests(DatosDePruebaMixin, TestCase):
    def _poner_foto(self):
        self.user.foto_perfil = archivo_png("foto.png")
        self.user.save()

    def test_get_avatar_url_usa_la_vista_de_foto(self):
        self._poner_foto()

        self.assertEqual(
            self.user.get_avatar_url,
            reverse("foto_perfil", kwargs={"username": self.user.username}),
        )

    def test_la_vista_sirve_la_foto(self):
        self._poner_foto()

        response = self.client.get(
            reverse("foto_perfil", kwargs={"username": self.user.username})
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/png")
        contenido = b"".join(response.streaming_content)
        response.close()
        esperado = self.user.foto_perfil.read()
        self.user.foto_perfil.close()
        self.assertEqual(contenido, esperado)

    def test_sin_foto_da_404(self):
        response = self.client.get(
            reverse("foto_perfil", kwargs={"username": self.user.username})
        )

        self.assertEqual(response.status_code, 404)
