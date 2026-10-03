import re
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.template import Context, Template
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from .models import Apunte, Materia, Profesor, UsuarioCustom
from .validators import TAMANIO_MAXIMO_PDF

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
        self.assertNotContains(response, "Descargar PDF")
        self.assertNotContains(response, "youtube-nocookie.com")
        self.assertNotContains(response, "<iframe")
        self.assertNotContains(response, "bi-file-earmark-arrow-down")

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
        self.assertContains(response, self.apunte.archivo.url)
        self.assertContains(response, "Descargar PDF")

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
        self.assertIn("creadas", salida.getvalue())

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