# AGENTS.md

Plataforma acadÃ©mica para compartir apuntes (PDF) â€” TP2 de POO III. Django 5.2, SQLite, sin frontend build.

## Comandos

Windows-first: el venv vive en `.venv` y los `.bat` son la vÃ­a de arranque del proyecto.

```powershell
.\iniciar_servidor.bat                    # crea .venv + deps + migrate + datos iniciales + runserver
.\.venv\Scripts\python.exe manage.py test
.\.venv\Scripts\python.exe manage.py makemigrations core
```

- PreferÃ­ el intÃ©rprete del venv explÃ­citamente (`.venv\Scripts\python.exe`) en vez de asumir un `python` global.
- Tests: runner nativo de Django, todo en `core/tests.py` (`TestCase`). Suite completa = 70 tests, ~100 s.
  Un solo test: `.\.venv\Scripts\python.exe manage.py test core.tests.PlataformaViewsTests.test_home_lists_notes_and_searches_by_subject`
- Antes de dar por terminado: `manage.py check` + `manage.py test`.
- Con `DJANGO_DEBUG=0` y una `DJANGO_SECRET_KEY` real, `manage.py check --deploy` sale limpio.
- Comandos propios: `manage.py cargar_datos_iniciales` (materias) y `manage.py generar_iconos` (PWA).
- **No hay linter, formateador ni typechecker.** Hay CI (`.github/workflows/ci.yml`) que corre `check` + `test`. No inventes comandos de `ruff`/`black`/`mypy`.
- Versiones verificadas: Python 3.12, Django 5.2.17, Pillow 12.3.0. El CI las pinea.

## Layout

- `config/` â€” settings y URLs raÃ­z. `config/urls.py` sirve media solo con `DEBUG=True`.
- `core/` â€” la Ãºnica app. `models.py`, `views.py`, `forms.py`, `urls.py`, `admin.py`, `validators.py`,
  `templatetags/apuntes_extras.py`, `management/commands/` (`cargar_datos_iniciales`, `generar_iconos`).
- `templates/` y `static/` â€” **en la raÃ­z del proyecto, no dentro de `core/`** (`TEMPLATES["DIRS"]` y `STATICFILES_DIRS`).
  Bootstrap 5.3.3 + Bootstrap Icons vÃ­a CDN, no hay npm. Lo propio: `static/css/app.css`, `static/js/app.js`.
- `db.sqlite3`, `media/` y `staticfiles/` estÃ¡n gitignored; no los commitees.

## Convenciones del proyecto

- **CÃ³digo y UI en espaÃ±ol**: identificadores (`UsuarioCustom`, `ApunteListView`, `fecha_creacion`), nombres de campos, textos de templates y mensajes.
- **Vistas genÃ©ricas de Django**, no funciones: `ApunteListView`, `ApunteCreateView`, `ApunteDetailView`, `PerfilView`, `RegistroView` en `core/views.py`, registradas en `core/urls.py` con `name=` en espaÃ±ol snake_case.
- El autor del apunte se asigna en `ApunteCreateView.form_valid` con `form.instance.usuario = self.request.user`; nunca en el template ni en el form. `CreateView` redirige vÃ­a `Apunte.get_absolute_url()`.
- Plantillas: `{% extends "base.html" %}` con `{% block title %}` / `{% block content %}` y `{% url 'nombre' %}`.
- RenderizÃ¡ campos con `{% include "includes/form_field.html" with field=field %}`. Las clases Bootstrap las pone `BootstrapFormMixin` en `core/forms.py` â€” no hardcodees `class="form-control"` en el template.
- **Los labels se parchean declarando el campo, no en `__init__`.** `BoundField.__init__` captura `self.label = self.field.label` en el momento de crearse, asÃ­ que `self.fields["x"].label = "..."` dentro de `__init__` puede no verse en el template (que renderiza `field.label`, no `fields[...].label`). Para `password1`/`password2` hay que redeclararlos a nivel de clase con `auth_forms.SetPasswordMixin.create_password_fields(label1=..., label2=...)`: eso gana contra las `declared_fields` de `BaseUserCreationForm` y ademÃ¡s conserva `strip=False`, el widget y los `help_text`.
- **`form_field.html` debe poner `id` en la ayuda y en el error.** El widget genera `aria-describedby="<auto_id>_helptext"` y `"<auto_id>_error"`; si los `<div>` no tienen esos ids, la referencia queda colgando y el lector de pantalla no anuncia ni la ayuda ni el error (5 referencias rotas en `/registro/` antes de arreglarlo). Con varios errores para el mismo campo, solo el primer `<div>` lleva el id.
- `{{ field.help_text|safe }}` es necesario: `password_validation` devuelve un `<ul>` de HTML. NingÃºn `help_text` del proyecto viene de datos del usuario, asÃ­ que no es un XSSVector; si agregÃ¡s uno editable, sacÃ¡ el `|safe`.
- EmitÃ­ confirmaciÃ³n con `django.contrib.messages` en `form_valid`; `base.html` ya las renderiza.
- Logout va por POST con `{% csrf_token %}` (ver `templates/base.html`). Mantenelo asÃ­.
- **Los comentarios `{# ... #}` de Django van TODO en una lÃ­nea y no pueden anidar llaves.** El lexer usa `r"{#.*?#}"` y `.` no matchea `\n`: un comentario de dos lÃ­neas no se reconoce y Django lo escapa como texto literal, que aparece en el HTML renderizado (ya rompiÃ³ la navbar una vez). Tampoco pongas `{#` o `#}` adentro del texto del comentario: el match corta en el primer `#}` interno y el resto se imprime. Si necesitÃ¡s varias lÃ­neas, ponÃ© `{# ... #}` en cada una.

## Navbar (silueta Ãºnica)

La barra delega su estilo en `static/css/app.css`, no en clases Bootstrap sueltas: `.app-navbar .au-nav-btn` (vidrio translÃºcido) y `.app-navbar .btn-light` (blanco solido). Reglas:

- Todos los controles comparten `border-radius: 999px`, `min-height: 2.5rem` y `font-weight: 600`. La navbar queda a 40px (mÃ¡s compacta); el resto de la pÃ¡gina usa 2.75rem de mÃ­nimo tÃ¡ctil.
- **Un solo `btn-light` por estado** = el CTA ("Subir apunte" con sesiÃ³n, "Crear cuenta" sin sesiÃ³n). Todo lo demÃ¡s es `au-nav-btn`. Dos blancos solidos o un `border-0` suelto hacen que el conjunto se vea desparejo.
- El texto del `btn-light` de la navbar es tinta oscura (`#1f2130`), **no** `var(--au-brand)`: en tema oscuro la marca es lavanda claro y sobre blanco quedarÃ­a ilegible.
- El `:focus` del buscador se re-declara en `.app-navbar .form-control:focus` porque el global usa el color de marca (indigo) sobre la barra Ã­ndigo = anillo invisible.
- Cada botÃ³n con label oculto (`d-none d-sm-inline`) necesita su `aria-label`, o en pantallas chicas el nombre accesible queda vacÃ­o (el Ã­cono es `aria-hidden`).

## Acceso al contenido (Punto de negocio)

El listado (`home`) y el detalle (`apunte_detail`) son **pÃºblicos**: los anÃ³nimos ven tÃ­tulo, materia,
cÃ³digo, profesor, autor, fecha y un extracto. Lo que exige sesiÃ³n se decide en
`templates/apunte_detail.html` con un `{% if user.is_authenticated %}`:

- Autenticado: descripciÃ³n completa, embed de YouTube (vÃ­a `youtube_embed`) y botÃ³n "Descargar PDF".
- AnÃ³nimo: `{{ apunte.descripcion|truncatewords:40|linebreaks }}`, la tarjeta `.au-gate` con el CTA, y
  links a `{% url 'login' %}?next={{ request.path }}` y `{% url 'registro' %}`.

Al agregar campos al detalle, decime vos si van del lado pÃºblico o del lado bloqueado, y mantenÃ© el
`{% if %}` en el template. **No** agregues `LoginRequiredMixin` a `ApunteDetailView`: el detalle es pÃºblico
por diseÃ±o, el bloqueo es de contenido, no de vista. `ApunteCreateView` sÃ­ lleva `LoginRequiredMixin`
(anÃ³nimo â†’ `302` a `/login/?next=/apuntes/nuevo/`, cubierto por `test_upload_requires_authentication`).
El gating es **solo de template**: ver la advertencia de `/media/` en "Trampas".

## Datos iniciales

- `Apunte.materia` es obligatorio y solo se creaba desde el admin: sin materias **no se puede publicar nada**. `cargar_datos_iniciales` lo resuelve con `update_or_create`, es **idempotente** (reejecutable sin duplicar). EditÃ¡ la lista `MATERIAS` en `core/management/commands/cargar_datos_iniciales.py` para adaptarla a la carrera; `--con-profesores` agrega profesores de ejemplo.
- `db.sqlite3` estÃ¡ gitignored: un clone nuevo arranca sin datos. CorrÃ© `migrate` + `cargar_datos_iniciales` + `createsuperuser`.

## PWA (instalable en el celular)

- `static/manifest.json`, `static/js/sw.js`, `static/js/app.js`, `static/offline.html`, `static/icons/*.png`.
- Los iconos PNG **se generan por cÃ³digo**: `manage.py generar_iconos` (usa Pillow, ya dependencia). CorrÃ©lo si cambiÃ¡s el color de la marca o agregÃ¡s un tamaÃ±o; despuÃ©s commiteÃ¡ los PNG.
- Para invalidar cachÃ©s tras un deploy, cambiÃ¡ `CACHE_VERSION` en `static/js/sw.js`.
- El SW solo se registra en contexto seguro (https o localhost). Navegaciones van **network-first** a propÃ³sito: en desarrollo una recarga siempre trae el CSS fresco. Si aun asÃ­ ves CSS viejo: DevTools â†’ Application â†’ Service Workers â†’ Unregister.
- Selectores del botÃ³n de tema anclan en `html[data-bs-theme=...]`, **no** en `[data-bs-theme=...]`: el `<nav>` tambiÃ©n lleva `data-bs-theme="dark"` y sin anclar en `html` los dos iconos quedan visibles.
- BotÃ³n "Instalar app": `#btn-instalar` en `templates/base.html` arranca con `d-none` y `instalarApp()` en `static/js/app.js` lo muestra solo al recibir `beforeinstallprompt`. El `preventDefault()` en ese evento es **obligatorio**: sin Ã©l el navegador muestra su propio minibanner y el botÃ³n nunca dispara. iOS Safari no emite ese evento (se instala por Compartir â†’ Agregar a pantalla de inicio), asÃ­ que ahÃ­ el botÃ³n queda oculto a propÃ³sito. Si lo mostrÃ¡s siempre, rompÃ©s el contrato de "solo si el navegador lo soporta".
- **La PWA web es suficiente** para el alcance del TP: instalable desde Chrome (Android) y Safari (iOS) sin
  build ni tienda. Si algÃºn dÃ­a se pide un `.apk`, es un paso aparte con Bubblewrap/TWA y **requiere un
  dominio HTTPS pÃºblico** para que Google valide el asset link; no se puede empaquetar apuntando a
  `localhost` o a la red del facultad.

## Trampas

- `AUTH_USER_MODEL = "core.UsuarioCustom"`. Cambiar el modelo de usuario o sus campos requiere migraciÃ³n nueva; borrar migraciones de `core` rompe la DB.
- Agregar un campo a un modelo NO crea la migraciÃ³n solo. Siempre `makemigrations core` junto al cambio de `models.py` (el CI corre `makemigrations --check` y falla si te olvidaste).
- El listado pagina de a 12 (`PUNTOS_POR_PAGINA`). En el template nunca llames `page_obj.previous_page_number` / `next_page_number` sin `{% if page_obj.has_previous %}` / `has_next %}`: si no existen esas pÃ¡ginas, Django lanza `EmptyPage` y el 500 revienta la vista.
- La conversiÃ³n de URL de YouTube a embed vive en el filtro `youtube_embed` de `core/templatetags/apuntes_extras.py`, no en las vistas.
- `settings.py` lee `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `DJANGO_LOG_LEVEL` y `DJANGO_SECURE_PROXY_HEADER` del entorno. No hay `.env` automÃ¡tico: exportÃ¡ las variables (ver `.env.example`). Con `DEBUG=0` se activan `SECURE_SSL_REDIRECT`, cookies seguras y HSTS.
- `SECURE_PROXY_SSL_HEADER` es indispensable detrÃ¡s de nginx/Cloudflare: sin Ã©l, `SECURE_SSL_REDIRECT` genera un loop de redirecciones.
- **En producciÃ³n `media/` NO se sirve**: `config/urls.py` solo lo expone con `DEBUG=True`, asÃ­ que el botÃ³n "Descargar PDF" da 404. Hay que servir `/media/` y `/static/` desde el servidor web (nginx). Alternativa: agregar WhiteNoise.
- **El gating de contenido es solo de template**: el HTML anÃ³nimo no incluye la URL del PDF, pero `/media/...` sigue siendo un GET servible para cualquiera que conozca la ruta. Con `DEBUG=True` (dev) es una fuga real; en producciÃ³n depende de cÃ³mo configures nginx: **no expongas `/media/` de forma anÃ³nima** si querÃ©s que el bloqueo se sostenga (nginx con `auth_request` o-storage privado + URLs firmadas). Si en algÃºn momento necesitÃ¡s bloqueo a nivel archivo, el camino es una vista de descarga con `login_required` + `FileResponse`, no un `if` en el template.
- El service worker cachea navegaciones network-first, asÃ­ que una pÃ¡gina de detalle cacheadaoffline puede mostrarse sin el botÃ³n de descarga. Es un caso borde aceptado; si molesta, excluÃ­ `/apuntes/` de `CACHE_NAVEGACION` en `static/js/sw.js` y bumpeÃ¡ `CACHE_VERSION`.
- Con `DEBUG=True` Django muestra su 404 tÃ©cnica y **ignora `templates/404.html`**. Para revisar el 404 real probalo con `DEBUG=False`.
- `Apunte.archivo` solo acepta `.pdf` y hasta 10 MB (`core/validators.py`, `TAMANIO_MAXIMO_PDF`). `apuntes_publicados`, `apuntes`, `calificaciones` son los `related_name` de los FKs. `related_name` solapado = `ImproperlyConfigured` al arrancar.
- `ALLOWED_HOSTS` incluye `testserver` por default porque los tests lo necesitan como header.
- **El proyecto vive dentro de OneDrive y SQLite sincronizado por OneDrive se puede corromper.** Si `check` falla con "database is locked" o `integrity_check` no da `ok`, movÃ© el repo fuera de OneDrive o el `db.sqlite3` a otra carpeta.
- El runner de tests corre con `DEBUG=False`, asÃ­ que **no** sirve `media/`: un test que GETee `apunte.archivo.url` necesita `override_settings(DEBUG=True)` y debe leer `streaming_content`, no `content`.

## Tests

- La suite aÃ­sla el filesystem: `DatosDePruebaMixin` (en `core/tests.py`) levanta un `MEDIA_ROOT` temporal por clase con `override_settings`. NingÃºn test escribe en `media/` real â€” mantenelo asÃ­ si agregÃ¡s tests.
- No borres archivos de `media/` con `assert` sobre rutas: usÃ¡ `SimpleUploadedFile` y el `MEDIA_ROOT` temporal.
- Tests del gating (en `PlataformaViewsTests`): `test_anonimo_ve_la_lista_de_apuntes`, `test_anonimo_ve_el_detalle_sin_el_contenido_bloqueado` (asserta `assertNotContains` de `/media/`, `<iframe`, "Descargar PDF"), `test_anonimo_solo_ve_un_extracto_de_la_descripcion`, `test_autenticado_ve_el_detalle_con_la_descarga_habilitada`, `test_autenticado_ve_el_video_embebido`.
- Tests del acceso (en `PlataformaViewsTests`): `test_login_creates_session_and_honors_next`, `test_login_with_wrong_password_does_not_open_session`, `test_login_page_disables_native_validation`, `test_registration_password_labels_stay_spanish_with_errors`, `test_form_fields_expose_the_ids_aria_describedby_points_to`. El del login faltaba: sin Ã©l los dos bugs de arriba entraron sin que nada los delatara.
- `test_detail_embeds_supported_youtube_url_and_offers_download` **requiere `force_login`**: asserts del embed + descarga, y el embed ya no se renderiza para anÃ³nimos.
- Ojo con `assertContains(response, "Iniciar sesiÃ³n")`: el template usa el carÃ¡cter real, no `&oacute;`. Con entidades HTML el assert falla aunque el texto se vea bien en el navegador.
- **`PlantillasSanidadTests.test_no_hay_comentarios_django_multilinea`**: escanea todos los `.html` de `templates/` y falla si alguna lÃ­nea abre `{#` sin cerrarla. Es la red de seguridad del lexer; no lo borres.
- `test_el_html_renderizado_no_muestra_sintaxis_de_template` pide `home`, `login` y `registro` y verifica que el HTML no contenga `{#`, `#}` ni `{%`.

## Git

- Rama de trabajo: `desarrollo`.
- Commits en conventional-commit y **en espaÃ±ol**: `feat: agrega bÃºsqueda por materia`, `fix: ...`. Solo commiteÃ¡ si el usuario lo pide.
- **Regla de `.gitattributes`**: en la Ãºltima coincidencia gana. `*.bat text eol=crlf` seguido de `*.bat -text` se anula: los `.bat` quedan como binarios. No pongas las dos.
- **`.gitignore` gana la Ãºltima coincidencia tambiÃ©n**: una lÃ­nea `!.env.example` seguida de otra `.env.example` deja el archivo ignorado. No repitas la regla al final.
- `abrir_opencode.bat` es personal: estÃ¡ des-trackeado (`git rm --cached`) y listado en `.gitignore`. Sigue en el disco pero nunca se sube.
- `AGENTS.md` **sÃ­ se versiona**: no lo pongas en `.gitignore`. Es documentaciÃ³n de convenciones y cualquier agente que clone el repo lo necesita.
- Los `__pycache__/*.pyc` estuvieron trackeados por un commit roto; ya se des-trackearon. No los vuelvas a agregar: ensucian el diff con binarios y rompen las herramientas que parsean el repo.
- `core.autocrlf=true` con `core.safecrlf=false`: sin esto, `git add` escupe `LF will be replaced by CRLF` y, si `safecrlf` estuviera en `true`, aborta el commit con `fatal: CRLF would be replaced by LF`.

## Pendiente (no es bug)

- `Profesor` se usa como select opcional en `ApunteForm` y como filtro del listado, pero no hay UI para crear ni editar profesores: solo se cargan desde el admin o con `cargar_datos_iniciales --con-profesores`.

## Trampas de las features agregadas (leelas antes de tocar esto)

- **`EsAutorMixin` necesita `get_test_func`.** `UserPassesTestMixin` busca un metodo llamado `test_<NombreDeLaClaSE>`; como el mixin se llama `EsAutorMixin`, un `test_es_autor` no se encuentra solo y `get_test_func` levanta `NotImplementedError` en **todas** las vistas de autor (editar, borrar, resumen). Devolver `return self.test_es_autor` a mano.
- **`{% if n <= promedio %}` no funciona en un template.** `n` sale de iterar `"12345"` (un caracter) y `promedio` es un float: la comparacion nunca se cumple y todas las estrellas salen vacias. `_estrellas()` en `core/views.py` devuelve los indices llenos y el template usa `{% if n in estrellas_promedio %}`.
- **`{{ promedio }}` sale como `3,5` en `es-ar`.** Si un test o un CSV necesita el punto decimal, `{{ promedio|unlocalize }}` con `{% load l10n %}`.
- **No se puede pasar una cadena con comillas a un filtro de template:** `{{ apunte.palabras_clave.split:"," }}` es `TemplateSyntaxError`. El split se hace en `ApunteDetailView.get_context_data` y llega como `palabras_clave_lista`.
- **`BootstrapFormMixin` consulta `self.errors` dentro de su `__init__`.** Eso dispara `full_clean()` -> `clean()` de tu form **antes** de que termines el `__init__`. Si tu `clean()` usa un atributo propio, asignalo antes de llamar a `super().__init__()` o el atributo todavia no existe.
- **`CalificacionComentarioForm` recibe `apunte` y `usuario` por keyword** desde `ApunteComentarioCreateView.get_form_kwargs`. No accomplishes lo mismo poniendo el apunte en `instance`: `clean()` corre antes de que `form_valid` lo asigne y el chequeo de "ya calificaste" no encontraria nada.
- **`ApunteCsvView` hereda de `ListView` solo para reutilizar `FiltrosApuntesMixin`**, pero su `get()` escribe la respuesta a mano. No lleva `LoginRequiredMixin` a proposito: el listado es publico y el CSV sale de la misma queryset.
- El boton "Exportar CSV" del listado pasa `?{{ request.GET.urlencode }}` para conservar los filtros.
- El toggle de ojo de las contrasenas vive en `static/js/app.js`: envuelve cada `input[type=password]` en un `.input-group` y agrega el boton. Usa `data-password-toggleSetup` para no duplicarlo.
- **`PerfilForm` no expone `username`**: el nombre de usuario no se cambia desde el perfil.
