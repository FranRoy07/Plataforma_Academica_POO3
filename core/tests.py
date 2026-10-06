import csv
import json
import os
import re
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from django.conf import settings
from django.core import mail
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.template import Context, Template
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from .forms import ApunteForm
from .models import Apunte, CalificacionComentario, Materia, Profesor, UsuarioCustom
from .resumenes import analizar_video, titulos_importantes
from .validators import TAMANIO_MAXIMO_PDF
from .youtube import obtener_metadatos

PDF = b"%PDF-1.4 contenido de prueba"


def archivo_pdf(nombre="apunte.pdf"):
    return SimpleUploadedFile(nombre, PDF, content_type="application/pdf")


class DatosDePruebaMixin:
    """Crea usuario, materia y apunte base reutilizando un MEDIA_ROOT temporal.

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
            username="estudiante", password="Clave-segura-123"
        )
        self.materia = Materia.objects.create(
            nombre="Programación", codigo="POO3", carrera="Informática"
        )
        self.apunte = Apunte.objects.create(
            titulo="Introducción a Django",
            descripcion="Apunte de prueba",
            archivo=archivo_pdf("django.pdf"),
            usuario=self.user,
            materia=self.materia,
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

        self.assertIn('const CACHE_VERSION = "v3";', sw)


class PlataformaViewsTests(DatosDePruebaMixin, TestCase):
    def test_home_lists_notes_and_searches_by_subject(self):
        response = self.client.get(reverse("home"), {"q": "Programación"})

        self.assertContains(response, "Introducción a Django")
        self.assertEqual(len(response.context["apuntes"]), 1)

    def test_home_search_without_results_shows_empty_state(self):
        response = self.client.get(reverse("home"), {"q": "inexistente"})

        self.assertEqual(len(response.context["apuntes"]), 0)
        self.assertContains(response, "No encontramos apuntes")

    def test_home_paginates_results(self):
        # La vista pagina de a 12; con 13 apuntes hay una segunda pagina.
        for numero in range(12):
            Apunte.objects.create(
                titulo=f"Apunte {numero}",
                descripcion="Para probar la paginacion",
                archivo=archivo_pdf(f"extra-{numero}.pdf"),
                usuario=self.user,
                materia=self.materia,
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
                "carrera": "Informática",
                "password1": "Una-clave-segura-123",
                "password2": "Una-clave-segura-123",
            },
        )

        self.assertRedirects(response, reverse("home"))
        self.assertTrue(UsuarioCustom.objects.filter(username="nueva").exists())
        self.assertTrue(self.client.session.get("_auth_user_id"))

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

    def test_authenticated_user_can_upload_a_pdf(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("apunte_nuevo"),
            {
                "titulo": "Nuevo material",
                "descripcion": "Notas de la clase",
                "archivo": archivo_pdf("nuevo.pdf"),
                "materia": self.materia.pk,
                "url_youtube": "",
                "profesor": "",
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

    def test_upload_rejects_a_non_pdf_file(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("apunte_nuevo"),
            {
                "titulo": "Archivo inválido",
                "descripcion": "No es un PDF",
                "archivo": SimpleUploadedFile(
                    "notas.txt", b"texto plano", content_type="text/plain"
                ),
                "materia": self.materia.pk,
                "url_youtube": "",
                "profesor": "",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Apunte.objects.filter(titulo="Archivo inválido").exists())

    def test_upload_rejects_a_file_over_the_size_limit(self):
        self.client.force_login(self.user)
        enorme = SimpleUploadedFile(
            "enorme.pdf", b"%PDF-1.4" + b"0" * (TAMANIO_MAXIMO_PDF + 1),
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
                "profesor": "",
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
                "profesor": "",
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
        self.assertContains(response, "Descargar PDF")
        # El PDF ya no se enlaza a /media/: pasa por la vista con login.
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

        # CAMBIO INTENCIONAL: el boton "Descargar PDF" ahora SI aparece, pero
        # deshabilitado. Pasa a ser parte de la promesa de la pagina: el
        # anonimo tiene que ver que el apunte es descargable y que le falta
        # iniciar sesion. Lo que no puede es la URL del archivo.
        self.assertContains(response, "Descargar PDF")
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
        self.assertContains(response, "Descargar PDF")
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


class CargarDatosInicialesTests(TestCase):
    def test_creates_materias_and_is_idempotent(self):
        salida = StringIO()

        call_command("cargar_datos_iniciales", stdout=salida)
        self.assertGreater(Materia.objects.count(), 0)
        self.assertIn("Materias cargadas", salida.getvalue())

        # Correrlo de nuevo no debe duplicar nada.
        total = Materia.objects.count()
        call_command("cargar_datos_iniciales", stdout=StringIO())

        self.assertEqual(Materia.objects.count(), total)
        self.assertEqual(Profesor.objects.count(), 0)

    def test_updates_existing_materia_without_duplicating(self):
        Materia.objects.create(nombre="Viejo", codigo="POO3", carrera="Analisis")

        call_command("cargar_datos_iniciales", stdout=StringIO())

        materia = Materia.objects.get(codigo="POO3")
        self.assertNotEqual(materia.nombre, "Viejo")
        self.assertEqual(
            Materia.objects.filter(codigo="POO3").count(), 1
        )

    def test_profesores_are_optional(self):
        call_command("cargar_datos_iniciales", "--con-profesores", stdout=StringIO())

        self.assertGreater(Profesor.objects.count(), 0)


class GenerarIconosTests(TestCase):
    def test_command_writes_all_icons(self):
        import json
        from pathlib import Path

        from django.conf import settings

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


class ValidadorUrlYoutubeTests(DatosDePruebaMixin, TestCase):
    """El formulario solo acepta URLs de las que se puede sacar un video."""

    def datos(self, url_youtube):
        # El archivo va en files=, no en data=: los FileField se leen de ahi.
        return {
            "titulo": "Apunte con video",
            "descripcion": "Descripcion del apunte.",
            "materia": self.materia.pk,
            "url_youtube": url_youtube,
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


class ExportacionCsvTests(DatosDePruebaMixin, TestCase):
    """La exportación a CSV no puede romperse ni filtrar datos de otros."""

    def test_el_csv_responde_200_con_encabezado_y_filas(self):
        response = self.client.get(reverse("apunte_csv"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8-sig")
        self.assertIn("attachment;", response["Content-Disposition"])

        filas = list(csv.reader(StringIO(response.content.decode("utf-8-sig"))))
        self.assertEqual(filas[0][0], "Titulo")
        self.assertEqual(len(filas), 2)
        self.assertEqual(filas[1][0], self.apunte.titulo)

    def test_el_csv_respeta_la_busqueda(self):
        self.apunte.titulo = "Introducción a Django"
        self.apunte.save()
        Apunte.objects.create(
            titulo="Algebra lineal",
            descripcion="Matrices y determinantes",
            archivo=archivo_pdf("algebra.pdf"),
            usuario=self.user,
            materia=self.materia,
        )

        response = self.client.get(reverse("apunte_csv"), {"q": "Algebra"})

        filas = list(csv.reader(StringIO(response.content.decode("utf-8-sig"))))
        # Solo la fila que coincide con el filtro, mas el encabezado.
        self.assertEqual(len(filas), 2)
        self.assertEqual(filas[1][0], "Algebra lineal")

    def test_el_csv_es_publico_como_el_listado(self):
        response = self.client.get(reverse("apunte_csv"))

        self.assertEqual(response.status_code, 200)

    def test_el_csv_neutraliza_formulas_inyectadas(self):
        self.apunte.titulo = "=CMD()"
        self.apunte.save()

        response = self.client.get(reverse("apunte_csv"))

        cuerpo = response.content.decode("utf-8-sig")
        self.assertIn("'=CMD()", cuerpo)
        self.assertNotIn("\n=CMD()", cuerpo)


class CalificacionesTests(DatosDePruebaMixin, TestCase):
    """Una calificacion por usuario y apunte, con promedio visible."""

    def test_crear_calificacion_guarda_y_devuelve_al_detalle(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("apunte_comentario_nuevo", args=[self.apunte.pk]),
            {"puntuacion": "4", "comentario": "Me sirvio mucho"},
        )

        self.assertRedirects(
            response, f"{self.apunte.get_absolute_url()}#comentarios"
        )
        self.assertEqual(CalificacionComentario.objects.count(), 1)
        calificacion = CalificacionComentario.objects.get()
        self.assertEqual(calificacion.puntuacion, 4)
        self.assertEqual(calificacion.usuario_id, self.user.id)

    def test_no_se_puede_calificar_dos_veces_el_mismo_apunte(self):
        CalificacionComentario.objects.create(apunte=self.apunte, usuario=self.user, puntuacion=5)
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("apunte_comentario_nuevo", args=[self.apunte.pk]),
            {"puntuacion": "1", "comentario": ""},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(CalificacionComentario.objects.count(), 1)
        self.assertContains(response, "Ya calificaste este apunte")

    def test_calificar_requiere_sesion(self):
        response = self.client.post(
            reverse("apunte_comentario_nuevo", args=[self.apunte.pk]),
            {"puntuacion": "3"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(CalificacionComentario.objects.count(), 0)

    def test_el_detalle_muestra_el_promedio(self):
        otro = UsuarioCustom.objects.create_user(username="otro", password="Clave-segura-123")
        CalificacionComentario.objects.create(apunte=self.apunte, usuario=self.user, puntuacion=5)
        CalificacionComentario.objects.create(apunte=self.apunte, usuario=otro, puntuacion=2)

        response = self.client.get(self.apunte.get_absolute_url())

        self.assertContains(response, "3.5")

    def test_el_autor_no_ve_el_boton_de_calificar(self):
        self.client.force_login(self.user)

        response = self.client.get(self.apunte.get_absolute_url())

        self.assertNotContains(response, reverse("apunte_comentario_nuevo", args=[self.apunte.pk]))


class FiltrosListadoTests(DatosDePruebaMixin, TestCase):
    """Orden, filtro por profesor y exportacion desde el listado."""

    def setUp(self):
        super().setUp()
        self.profesor = Profesor.objects.create(nombre="Ada", apellido="Lovelace")
        self.apunte.profesor = self.profesor
        self.apunte.url_youtube = "https://youtu.be/ZY6q1NL-DuQ"
        self.apunte.save()

    def test_filtrar_por_profesor(self):
        response = self.client.get(reverse("home"), {"profesor": self.profesor.pk})

        self.assertEqual(list(response.context["apuntes"]), [self.apunte])

    def test_filtrar_por_profesor_sin_coincidencia(self):
        response = self.client.get(reverse("home"), {"profesor": self.profesor.pk + 999})

        self.assertEqual(list(response.context["apuntes"]), [])

    def test_ordenar_por_titulo(self):
        Apunte.objects.create(
            titulo="Zebra de algebras",
            descripcion="Otra materia",
            archivo=archivo_pdf("zebra.pdf"),
            usuario=self.user,
            materia=self.materia,
        )

        response = self.client.get(reverse("home"), {"orden": "titulo"})

        titulos = [a.titulo for a in response.context["apuntes"]]
        self.assertEqual(titulos, sorted(titulos))

    def test_orden_invalido_cae_a_recientes(self):
        response = self.client.get(reverse("home"), {"orden": "DROP TABLE"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["orden"], "recientes")

    def test_filtro_con_video(self):
        response = self.client.get(reverse("home"), {"con_video": "1"})

        self.assertEqual(list(response.context["apuntes"]), [self.apunte])

    def test_el_listado_enlaza_al_csv_conservando_los_filtros(self):
        response = self.client.get(reverse("home"), {"q": "Django"})

        self.assertContains(response, reverse("apunte_csv"))
        self.assertContains(response, "q=Django")


class ResumenApunteTests(DatosDePruebaMixin, TestCase):
    """El resumen se genera a pedido del autor y queda guardado."""

    def setUp(self):
        super().setUp()
        self.apunte.descripcion = (
            "El patron Observer define una relacion uno a muchos entre objetos. "
            "El sujeto notifica a los observadores cuando cambia su estado. "
            "Se usa en eventos de la interfaz grafica y en notificaciones."
        )
        self.apunte.save()

    def test_el_autor_genera_el_resumen(self):
        self.client.force_login(self.user)

        response = self.client.post(reverse("apunte_resumen", args=[self.apunte.pk]))

        self.assertRedirects(response, self.apunte.get_absolute_url())
        self.apunte.refresh_from_db()
        self.assertTrue(self.apunte.resumen_ia)
        self.assertTrue(self.apunte.palabras_clave)

    def test_otro_usuario_no_puede_generar_el_resumen(self):
        otro = UsuarioCustom.objects.create_user(username="otro", password="Clave-segura-123")
        self.client.force_login(otro)

        response = self.client.post(reverse("apunte_resumen", args=[self.apunte.pk]))

        self.assertEqual(response.status_code, 403)
        self.apunte.refresh_from_db()
        self.assertEqual(self.apunte.resumen_ia, "")

    def test_el_resumen_exige_metodo_post(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("apunte_resumen", args=[self.apunte.pk]))

        self.assertEqual(response.status_code, 405)

    def test_anonimo_no_puede_generar_el_resumen(self):
        response = self.client.post(reverse("apunte_resumen", args=[self.apunte.pk]))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    def test_el_resumen_es_publico_pero_solo_lo_genera_el_autor(self):
        # CAMBIO INTENCIONAL: el resumen paso a ser publico. Generarlo sigue
        # siendo del autor (test_otro_usuario_no_puede_generar_el_resumen), pero
        # leerlo ya no es contenido premium.
        self.apunte.resumen_ia = "Resumen de prueba"
        self.apunte.palabras_clave = "observer, patron"
        self.apunte.save()

        anonimo = self.client.get(self.apunte.get_absolute_url())
        self.assertContains(anonimo, "Resumen de prueba")
        self.assertContains(anonimo, "observer")
        # Pero el boton de generar no aparece para el anonimo.
        self.assertNotContains(anonimo, "Generar resumen")

        self.client.force_login(self.user)
        autor = self.client.get(self.apunte.get_absolute_url())
        self.assertContains(autor, "Resumen de prueba")
        self.assertContains(autor, "observer")
        # El apunte ya tiene resumen, asi que el boton dice "Regenerar".
        self.assertContains(autor, "Regenerar")

        sin_resumen = Apunte.objects.create(
            titulo="Apunto sin resumen",
            descripcion="Apunte de prueba",
            archivo=archivo_pdf("sin_resumen.pdf"),
            usuario=self.user,
            materia=self.materia,
        )
        respuesta = self.client.get(sin_resumen.get_absolute_url())
        self.assertContains(respuesta, "Generar resumen")


class EdicionApuntesTests(DatosDePruebaMixin, TestCase):
    """Editar y borrar son solo del autor."""

    def test_otro_usuario_no_puede_editar(self):
        otro = UsuarioCustom.objects.create_user(username="otro", password="Clave-segura-123")
        self.client.force_login(otro)

        response = self.client.get(reverse("apunte_editar", args=[self.apunte.pk]))

        self.assertEqual(response.status_code, 403)

    def test_editar_conserva_el_pdf_si_no_se_sube_uno_nuevo(self):
        self.client.force_login(self.user)
        archivo_original = self.apunte.archivo.name

        response = self.client.post(
            reverse("apunte_editar", args=[self.apunte.pk]),
            {
                "titulo": "Introducción a Django corregida",
                "descripcion": self.apunte.descripcion,
                "materia": self.materia.pk,
                "archivo": "",
                "url_youtube": "",
            },
        )

        self.assertRedirects(response, self.apunte.get_absolute_url())
        self.apunte.refresh_from_db()
        self.assertEqual(self.apunte.titulo, "Introducción a Django corregida")
        self.assertEqual(self.apunte.archivo.name, archivo_original)

    def test_borrar_el_apunte_lo_elimina(self):
        self.client.force_login(self.user)

        response = self.client.post(reverse("apunte_borrar", args=[self.apunte.pk]))

        self.assertRedirects(response, reverse("home"))
        self.assertFalse(Apunte.objects.filter(pk=self.apunte.pk).exists())

    def test_otro_usuario_no_puede_borrar(self):
        otro = UsuarioCustom.objects.create_user(username="otro", password="Clave-segura-123")
        self.client.force_login(otro)

        response = self.client.post(reverse("apunte_borrar", args=[self.apunte.pk]))

        self.assertEqual(response.status_code, 403)
        self.assertTrue(Apunte.objects.filter(pk=self.apunte.pk).exists())


class EditarPerfilTests(DatosDePruebaMixin, TestCase):
    def test_actualiza_los_datos_del_usuario(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("perfil_editar"),
            {
                "first_name": "Ana",
                "last_name": "Gomez",
                "email": "ana@correo.com",
                "carrera": "Informática",
                "biografia": "Estudiante de POO III",
            },
        )

        self.assertRedirects(response, reverse("perfil"))
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "Ana")
        self.assertEqual(self.user.email, "ana@correo.com")

    def test_editar_perfil_requiere_sesion(self):
        response = self.client.get(reverse("perfil_editar"))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])


class RecuperarContrasenaTests(TestCase):
    """El enlace por email debe llevar a un formulario que cambia la clave."""

    def setUp(self):
        self.usuario = UsuarioCustom.objects.create_user(
            username="estudiante", email="ana@correo.com", password="Clave-vieja-123"
        )

    def test_el_formulario_pide_el_email(self):
        response = self.client.get(reverse("password_reset"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Email")

    def test_el_flujo_completo_cambia_la_contrasena(self):
        with override_settings(
            EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
        ):
            self.client.post(reverse("password_reset"), {"email": "ana@correo.com"})
            self.assertEqual(len(mail.outbox), 1)

            cuerpo = mail.outbox[0].body
            enlace = re.search(r"http://testserver(/recuperar/\S+)", cuerpo).group(1)

            # Django 5 redirige el enlace con token a una URL sin token por
            # seguridad (evita filtrarlo por el Referer); hay que seguir ese 302.
            respuesta = self.client.get(enlace)
            formulario = self.client.get(respuesta["Location"])
            self.assertEqual(formulario.status_code, 200)

            self.client.post(
                respuesta["Location"],
                {"new_password1": "Clave-nueva-123", "new_password2": "Clave-nueva-123"},
            )

        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password("Clave-nueva-123"))
        self.assertFalse(self.usuario.check_password("Clave-vieja-123"))

    def test_con_la_contrasena_nueva_se_puede_iniciar_sesion(self):
        with override_settings(
            EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
        ):
            self.client.post(reverse("password_reset"), {"email": "ana@correo.com"})
            cuerpo = mail.outbox[0].body
            enlace = re.search(r"http://testserver(/recuperar/\S+)", cuerpo).group(1)
            respuesta = self.client.get(enlace)
            self.client.post(
                respuesta["Location"],
                {"new_password1": "Clave-nueva-123", "new_password2": "Clave-nueva-123"},
            )

        self.client.logout()
        response = self.client.post(
            reverse("login"), {"username": "estudiante", "password": "Clave-nueva-123"}
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("home"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.usuario.id)

    def test_email_desconocido_no_filtra_que_usuarios_existen(self):
        with override_settings(
            EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
        ):
            response = self.client.post(reverse("password_reset"), {"email": "nadie@correo.com"})

        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)


# ---------------------------------------------------------------------------
# Plan de estudios, preview del PDF, resumen del video y CI
# ---------------------------------------------------------------------------


class PlanDeEstudiosTests(TestCase):
    """Las 51 materias de la carrera, con su año y su código."""

    def test_el_plan_tiene_las_51_materias_por_anio(self):
        from .management.commands.cargar_datos_iniciales import MATERIAS

        self.assertEqual(len(MATERIAS), 51)
        self.assertEqual(len({codigo for codigo, _, _ in MATERIAS}), 51)

        por_anio = {}
        for _, _, anio in MATERIAS:
            por_anio[anio] = por_anio.get(anio, 0) + 1
        self.assertEqual(
            por_anio, {1: 9, 2: 11, 3: 10, 4: 10, 5: 11}
        )

    def test_cargar_datos_iniciales_es_idempotente(self):
        call_command("cargar_datos_iniciales", verbosity=0)
        call_command("cargar_datos_iniciales", verbosity=0)

        self.assertEqual(Materia.objects.count(), 51)

    def test_todas_las_materias_cargan_con_anio_y_carrera(self):
        call_command("cargar_datos_iniciales", verbosity=0)

        validos = {valor for valor, _ in Materia.ANIOS}
        for materia in Materia.objects.all():
            with self.subTest(codigo=materia.codigo):
                self.assertIn(materia.anio, validos)
                self.assertEqual(materia.carrera, "Licenciatura en Informática")

    def test_limpiar_borra_materia_sin_apuntes(self):
        materia = Materia.objects.create(
            nombre="Materia vieja", codigo="VIEJA", carrera="Carrera vieja", anio=3
        )
        call_command("cargar_datos_iniciales", "--limpiar", verbosity=0)

        self.assertFalse(Materia.objects.filter(codigo="VIEJA").exists())

    def test_limpiar_conserva_materia_con_apuntes(self):
        """Una materia vieja con apuntes NO se borra: no se pierden apuntes."""
        materia = Materia.objects.create(
            nombre="Materia con apuntes", codigo="CONAP", carrera="Carrera vieja", anio=3
        )
        usuario = UsuarioCustom.objects.create_user(
            username="dueño", password="Clave-segura-123"
        )
        Apunte.objects.create(
            titulo="Apunte que no se puede perder",
            descripcion="Apunte de prueba",
            archivo=archivo_pdf(),
            usuario=usuario,
            materia=materia,
        )
        self.assertEqual(Apunte.objects.count(), 1)

        with mock.patch("sys.stdout") as salida:
            call_command("cargar_datos_iniciales", "--limpiar", verbosity=0)
            aviso = "\n".join(
                str(llamada) for llamada in salida.write.call_args_list
            )

        self.assertTrue(Materia.objects.filter(codigo="CONAP").exists())
        self.assertEqual(Apunte.objects.count(), 1)
        self.assertIn("CONAP", aviso)

    def test_limpiar_conserva_los_apuntes_de_las_materias_del_plan(self):
        """Las materias del plan se actualizan, no se recrean: el FK no se pierde."""
        materia = Materia.objects.create(
            nombre="Nombre viejo", codigo="REDES", carrera="Carrera vieja", anio=1
        )
        usuario = UsuarioCustom.objects.create_user(
            username="estudiante", password="Clave-segura-123"
        )
        apunte = Apunte.objects.create(
            titulo="Apunte de Redes",
            descripcion="Apunte de prueba",
            archivo=archivo_pdf(),
            usuario=usuario,
            materia=materia,
        )

        call_command("cargar_datos_iniciales", "--limpiar", verbosity=0)

        materia.refresh_from_db()
        apunte.refresh_from_db()
        self.assertEqual(materia.nombre, "Comunicación y Redes I")
        self.assertEqual(materia.anio, 2)
        self.assertEqual(apunte.materia_id, materia.pk)

    def test_el_formulario_agrupa_las_materias_por_anio(self):
        call_command("cargar_datos_iniciales", verbosity=0)

        form = ApunteForm()
        grupos = form.fields["materia"].choices

        # Un optgroup por año, en orden.
        self.assertEqual(
            [etiqueta for etiqueta, _ in grupos],
            ["1.º año", "2.º año", "3.º año", "4.º año", "5.º año"],
        )
        # Cada opción es (pk real, nombre) y cae dentro del grupo correcto.
        total = 0
        for etiqueta_grupo, opciones in grupos:
            anio_esperado = etiqueta_grupo.split(" ")[0]
            for valor, etiqueta in opciones:
                with self.subTest(etiqueta=etiqueta):
                    materia = Materia.objects.get(pk=valor)
                    self.assertEqual(etiqueta, materia.nombre)
                    self.assertEqual(materia.anio, int(anio_esperado[0]))
                total += 1
        self.assertEqual(total, 51)


class PreviewPdfTests(DatosDePruebaMixin, TestCase):
    """La 1.ª página del PDF es pública; el archivo completo no."""

    def test_el_anonimo_ve_la_preview_pero_no_el_pdf(self):
        self.apunte.preview_pdf.name = "previews/ejemplo_preview.png"
        self.apunte.save(update_fields=["preview_pdf"])

        response = self.client.get(self.apunte.get_absolute_url())

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response, reverse("apunte_preview", kwargs={"pk": self.apunte.pk})
        )
        self.assertNotContains(response, self.apunte.archivo.url)
        self.assertNotContains(
            response, reverse("apunte_descargar", kwargs={"pk": self.apunte.pk})
        )

    def test_la_preview_es_publica_y_devuelve_png(self):
        self.apunte.preview_pdf.save(
            "ejemplo_preview.png",
            ContentFile(b"\x89PNG\r\n\x1a\ncontenido de prueba"),
            save=True,
        )

        response = self.client.get(
            reverse("apunte_preview", kwargs={"pk": self.apunte.pk})
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/png")

    def test_la_preview_404_si_el_apunte_no_tiene(self):
        response = self.client.get(
            reverse("apunte_preview", kwargs={"pk": self.apunte.pk})
        )

        self.assertEqual(response.status_code, 404)

    def test_descargar_el_pdf_anonimo_va_al_login(self):
        response = self.client.get(
            reverse("apunte_descargar", kwargs={"pk": self.apunte.pk})
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    def test_el_autenticado_descarga_el_pdf(self):
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("apunte_descargar", kwargs={"pk": self.apunte.pk})
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn("attachment", response["Content-Disposition"])
        # Con DEBUG=False el test runner no sirve media/: hay que leer el stream.
        self.assertIn(b"contenido de prueba", b"".join(response.streaming_content))

    def test_generar_preview_con_un_pdf_real(self):
        """Con un PDF de verdad sale un PNG de la 1.ª página."""
        from PIL import Image

        from .previews import generar_preview

        apunte = self._crear_apunte_con_pdf_real("Apunte con PDF real")
        apunte.refresh_from_db()

        self.assertTrue(generar_preview(apunte))
        self.assertTrue(apunte.preview_pdf.name.startswith("previews/"))

        with Image.open(Path(apunte.preview_pdf.path)) as imagen:
            self.assertEqual(imagen.format, "PNG")
            self.assertEqual(imagen.mode, "RGB")
            self.assertGreater(imagen.width, 0)
            self.assertGreater(imagen.height, 0)

    def test_la_preview_se_borra_cuando_se_sube_otro_pdf(self):
        """Cambiar el PDF no puede dejar la imagen de la pagina anterior."""
        from .previews import generar_preview

        apunte = self._crear_apunte_con_pdf_real("Apunte que cambia de PDF")
        apunte.refresh_from_db()
        self.assertTrue(generar_preview(apunte))
        primera = Path(apunte.preview_pdf.path)
        self.assertTrue(primera.is_file())

        # Se sube un PDF nuevo: la preview tiene que volver a renderizarse y el
        # archivo viejo no puede quedar dando vueltas en media/.
        self._escribir_pdf_valido(apunte.archivo.path, texto="Version nueva")
        self.assertTrue(generar_preview(apunte))
        self.assertFalse(
            primera.exists(), "Quedo el archivo de la preview anterior"
        )
        self.assertNotEqual(apunte.preview_pdf.name, f"previews/{primera.name}")

    def _crear_apunte_con_pdf_real(self, titulo):
        """Crea un apunte cuyo archivo en disco es un PDF valido de una pagina.

        El campo es FileField, no ImageField: `apunte.archivo.path` solo existe
        si el FieldFile tiene nombre. Por eso primero se sube un archivo
        cualquiera y despues se pisa el contenido con un PDF de verdad.
        """
        apunte = Apunte.objects.create(
            titulo=titulo,
            descripcion="Apunte de prueba",
            archivo=archivo_pdf("real.pdf"),
            usuario=self.user,
            materia=self.materia,
        )
        self._escribir_pdf_valido(apunte.archivo.path)
        return apunte

    def _escribir_pdf_valido(self, ruta, texto="Apunte de prueba"):
        """Escribe un PDF minimo de una pagina, sin dependencias externas.

        A mano y no con reportlab: es un archivo de test, agregar una libreria
        solo para esto no vale.
        """
        contenido = b"BT /F1 24 Tf 72 700 Td (" + texto.encode() + b") Tj ET\n"
        objetos = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
            b"<< /Length " + str(len(contenido)).encode() + b" >>\nstream\n"
            + contenido
            + b"endstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        ]
        pdf = bytearray(b"%PDF-1.4\n")
        posiciones = []
        for numero, objeto in enumerate(objetos, start=1):
            posiciones.append(len(pdf))
            pdf += f"{numero} 0 obj\n".encode() + objeto + b"\nendobj\n"
        inicio_xref = len(pdf)
        pdf += f"xref\n0 {len(objetos) + 1}\n".encode()
        pdf += b"0000000000 65535 f \n"
        for posicion in posiciones:
            pdf += f"{posicion:010d} 00000 n \n".encode()
        pdf += (
            f"trailer\n<< /Size {len(objetos) + 1} /Root 1 0 R >>\n"
            f"startxref\n{inicio_xref}\n%%EOF\n"
        ).encode()
        Path(ruta).write_bytes(bytes(pdf))

    def test_generar_preview_no_rompe_con_un_pdf_invalido(self):
        """El PDF de prueba de la suite no es un PDF real: no debe levantar error.

        Publicar un apunte no puede depender de que la preview se genere.
        """
        from .previews import generar_preview

        self.assertFalse(generar_preview(self.apunte))
        # El campo queda como estaba (null=True, sin nombre), no como un nombre
        # a medio escribir.
        self.assertIn(self.apunte.preview_pdf.name, (None, ""))

    def test_generar_preview_sin_archivo_devuelve_false(self):
        from .previews import generar_preview

        apunte = Apunte.objects.create(
            titulo="Apunte sin archivo",
            descripcion="Apunte de prueba",
            usuario=self.user,
            materia=self.materia,
        )

        self.assertFalse(generar_preview(apunte))


class GenerarPreviewsCommandTests(DatosDePruebaMixin, TestCase):
    def test_el_comando_genera_las_que_faltan(self):
        from .previews import generar_preview

        self.apunte.preview_pdf.name = "previews/ya_existe.png"
        self.apunte.save(update_fields=["preview_pdf"])

        out = StringIO()
        # Sin --rehacer no toca la que ya existe; el comando no falla igual.
        call_command("generar_previews", stdout=out)
        self.assertIn("Previews generadas", out.getvalue())

        apunte_sin_preview = Apunte.objects.create(
            titulo="Segundo apunte",
            descripcion="Apunte de prueba",
            archivo=archivo_pdf("otro.pdf"),
            usuario=self.user,
            materia=self.materia,
        )
        apunte_sin_preview.preview_pdf.name = ""
        apunte_sin_preview.save(update_fields=["preview_pdf"])

        out = StringIO()
        call_command("generar_previews", stdout=out)
        self.assertIn("1", out.getvalue())


class YoutubeOembedTests(SimpleTestCase):
    """oEmbed no se testea contra la red: urlopen va simulado."""

    RESPUESTA = {
        "title": "POO III - Herencia y Polimorfismo",
        "author_name": "Canal de la facultad",
        "thumbnail_url": "https://i.ytimg.com/vi/abc/maxres.jpg",
    }

    def _mock(self, payload):
        respuesta = mock.MagicMock()
        respuesta.read.return_value = (
            payload if isinstance(payload, bytes) else __import__("json").dumps(payload).encode()
        )
        contexto = mock.MagicMock()
        contexto.__enter__.return_value = respuesta
        return mock.patch(
            "core.youtube.urllib.request.urlopen", return_value=contexto
        )

    def test_devuelve_titulo_y_canal(self):
        with self._mock(self.RESPUESTA):
            datos = obtener_metadatos("https://youtu.be/abcdefghijk")

        self.assertEqual(datos["titulo"], "POO III - Herencia y Polimorfismo")
        self.assertEqual(datos["canal"], "Canal de la facultad")

    def test_sin_video_devuelve_none(self):
        self.assertIsNone(obtener_metadatos(""))
        self.assertIsNone(obtener_metadatos(None))

    def test_error_de_red_devuelve_none(self):
        import urllib.error

        with mock.patch(
            "core.youtube.urllib.request.urlopen",
            side_effect=urllib.error.URLError("sin red"),
        ):
            self.assertIsNone(obtener_metadatos("https://youtu.be/abc"))

    def test_json_invalido_devuelve_none(self):
        with self._mock(b"esto no es json"):
            self.assertIsNone(obtener_metadatos("https://youtu.be/abc"))

    def test_video_privado_devuelve_none(self):
        with self._mock({"error": "not found"}):
            self.assertIsNone(obtener_metadatos("https://youtu.be/abc"))


class ResumenDelVideoTests(SimpleTestCase):
    """El resumen combina el título del video con la descripción del autor."""

    def test_titulos_importantes_separa_el_tema(self):
        titulos = titulos_importantes("POO III - Herencia y Polimorfismo (parte 2)")

        self.assertIn("Herencia y Polimorfismo (parte 2)", titulos)
        # "parte 2" no nombra un tema: se descarta.
        self.assertNotIn("parte 2", titulos)

    def test_titulos_importantes_sin_separador_devuelve_el_titulo(self):
        self.assertEqual(titulos_importantes("Herencia en POO"), ["Herencia en POO"])

    def test_titulos_importantes_sin_texto(self):
        self.assertEqual(titulos_importantes(""), [])
        self.assertEqual(titulos_importantes(None), [])

    def test_analizar_video_usa_el_titulo_y_la_descripcion(self):
        analisis = analizar_video(
            "Herencia y Polimorfismo",
            "Repaso de herencia, polimorfismo y clases abstractas con ejemplos de Java.",
        )

        self.assertTrue(analisis["palabras_clave"])
        self.assertIn("herencia", analisis["palabras_clave"])
        self.assertTrue(analisis["resumen"])
        self.assertEqual(analisis["titulos_importantes"], ["Herencia y Polimorfismo"])

    def test_analizar_video_sin_titulo_cae_a_la_descripcion(self):
        analisis = analizar_video("", "Repaso de herencia y polimorfismo.")

        self.assertIn("herencia", analisis["palabras_clave"])
        self.assertEqual(analisis["titulos_importantes"], [])


class ResumenVideoEnDetalleTests(DatosDePruebaMixin, TestCase):
    def test_el_anonimo_ve_el_titulo_y_el_canal_del_video(self):
        self.apunte.url_youtube = "https://youtu.be/abcdefghijk"
        self.apunte.titulo_video = "Herencia y Polimorfismo"
        self.apunte.canal_video = "Canal de la facultad"
        self.apunte.palabras_clave = "herencia, polimorfismo"
        self.apunte.resumen_ia = "Resumen del video"
        self.apunte.save()

        response = self.client.get(self.apunte.get_absolute_url())

        self.assertContains(response, "Herencia y Polimorfismo")
        self.assertContains(response, "Canal de la facultad")
        self.assertContains(response, "Resumen del video")
        self.assertContains(response, "Titulos importantes")
        self.assertContains(response, "Palabras clave")
        # El embed sigue bloqueado para el anonimo.
        self.assertNotContains(response, "<iframe")

    def test_el_autor_genera_el_resumen_del_video(self):
        self.apunte.url_youtube = "https://youtu.be/abcdefghijk"
        self.apunte.titulo_video = "Herencia y Polimorfismo"
        self.apunte.save()
        self.client.force_login(self.user)

        with mock.patch("core.views.obtener_metadatos", return_value=None):
            response = self.client.post(
                reverse("apunte_resumen", args=[self.apunte.pk])
            )

        self.assertRedirects(response, self.apunte.get_absolute_url())
        self.apunte.refresh_from_db()
        self.assertTrue(self.apunte.resumen_ia)
        self.assertTrue(self.apunte.palabras_clave)

    def test_publicar_un_apunte_guarda_el_titulo_del_video(self):
        self.client.force_login(self.user)
        datos = {
            "titulo": "Programación con Objetos III",
            "descripcion": "Apunte sobre herencia y polimorfismo con ejemplos.",
            "materia": self.materia.pk,
            "url_youtube": "https://youtu.be/abcdefghijk",
        }
        datos["archivo"] = archivo_pdf("nuevo.pdf")

        with mock.patch(
            "core.views.obtener_metadatos",
            return_value={"titulo": "POO III", "canal": "Facultad", "miniatura": ""},
        ):
            response = self.client.post(reverse("apunte_nuevo"), datos)

        apunte = Apunte.objects.get(titulo="Programación con Objetos III")
        self.assertRedirects(response, apunte.get_absolute_url())
        self.assertEqual(apunte.titulo_video, "POO III")
        self.assertEqual(apunte.canal_video, "Facultad")


class FiltroAnioTests(DatosDePruebaMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.materia_tercer_anio = Materia.objects.create(
            nombre="Programación con Objetos III",
            codigo="POO3BIS",
            carrera="Licenciatura en Informática",
            anio=3,
        )
        self.apunte_tercer_anio = Apunte.objects.create(
            titulo="Apunte del tercer año",
            descripcion="Apunte de prueba",
            archivo=archivo_pdf("tercer.pdf"),
            usuario=self.user,
            materia=self.materia_tercer_anio,
        )

    def test_el_listado_filtra_por_anio(self):
        response = self.client.get(reverse("home"), {"anio": 3})

        self.assertEqual(list(response.context["apuntes"]), [self.apunte_tercer_anio])

        response = self.client.get(reverse("home"), {"anio": 1})
        self.assertEqual(list(response.context["apuntes"]), [self.apunte])

    def test_el_csv_respeta_el_filtro_de_anio(self):
        response = self.client.get(reverse("apunte_csv"), {"anio": 3})

        self.assertEqual(response.status_code, 200)
        filas = list(csv.reader(StringIO(response.content.decode("utf-8-sig"))))
        cuerpo = filas[1:]
        self.assertEqual(len(cuerpo), 1)
        self.assertIn("Apunte del tercer año", cuerpo[0])

    def test_un_anio_invalido_se_ignora(self):
        response = self.client.get(reverse("home"), {"anio": "99"})

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context["anio_seleccionado"])
        self.assertEqual(response.context["apuntes"].count(), 2)

    def test_el_anio_aparece_en_el_detalle(self):
        response = self.client.get(self.apunte.get_absolute_url())

        self.assertContains(response, "1.º año")


class EntornoDeTestsTests(SimpleTestCase):
    """El guard que evita que el CI se rompa con el redirect a HTTPS."""

    def test_las_peticiones_en_la_suite_no_se_redirigen_a_https(self):
        """Si SECURE_SSL_REDIRECT se prende, TODA la suite falla con 301.

        El cliente de tests de Django habla http, asi que con el redirect activo
        cada GET devuelve 301 y ningun assert de status_code 200 se cumple. El
        CI exporta DJANGO_DEBUG=0, asi que sin el guard de settings el build se
        pone rojo en cada push.
        """
        self.assertFalse(
            settings.SECURE_SSL_REDIRECT,
            "SECURE_SSL_REDIRECT activo durante la suite: todos los tests de "
            "respuesta van a recibir 301 en vez de 200.",
        )

    def test_el_guard_apaga_el_redirect_aunque_debug_este_apagado(self):
        """Reproduce el ambiente del CI: DJANGO_DEBUG=0 + manage.py test.

        settings.py calcula SECURE_SSL_REDIRECT en tiempo de import, asi que un
        override_settings(DEBUG=False) no alcanza: hay que arrancar un proceso
        con la variable de entorno puesta y sys.argv con "test", como hace el
        job del workflow.
        """
        import subprocess
        import sys

        codigo = (
            "import os, sys, django;"
            "os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings');"
            "sys.argv = ['manage.py', 'test'];"
            "django.setup();"
            "from django.conf import settings;"
            "print('DEBUG', settings.DEBUG);"
            "print('REDIRECT', settings.SECURE_SSL_REDIRECT)"
        )
        entorno = {
            **os.environ,
            "DJANGO_DEBUG": "0",
            "PYTHONPATH": str(settings.BASE_DIR),
        }
        salida = subprocess.run(
            [sys.executable, "-c", codigo],
            capture_output=True,
            text=True,
            env=entorno,
            cwd=str(settings.BASE_DIR),
        )

        self.assertEqual(salida.returncode, 0, salida.stderr)
        lineas = salida.stdout.strip().splitlines()
        self.assertIn("DEBUG False", lineas)
        # El redirect se apaga, pero el resto del endurecimiento sigue igual.
        self.assertIn("REDIRECT False", lineas)

    def test_el_endurecimiento_no_se_relaja_durante_la_suite(self):
        """El guard apaga SOLO el redirect: cookies seguras y HSTS siguen."""
        import subprocess
        import sys

        codigo = (
            "import os, sys, django;"
            "os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings');"
            "sys.argv = ['manage.py', 'test'];"
            "django.setup();"
            "from django.conf import settings;"
            "print('HSTS', settings.SECURE_HSTS_SECONDS);"
            "print('COOKIE', settings.SESSION_COOKIE_SECURE)"
        )
        entorno = {
            **os.environ,
            "DJANGO_DEBUG": "0",
            "PYTHONPATH": str(settings.BASE_DIR),
        }
        salida = subprocess.run(
            [sys.executable, "-c", codigo],
            capture_output=True,
            text=True,
            env=entorno,
            cwd=str(settings.BASE_DIR),
        )

        self.assertEqual(salida.returncode, 0, salida.stderr)
        lineas = salida.stdout.strip().splitlines()
        self.assertIn("HSTS 31536000", lineas)
        self.assertIn("COOKIE True", lineas)