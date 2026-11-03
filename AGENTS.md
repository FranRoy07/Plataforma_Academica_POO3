# AGENTS.md

Plataforma académica para compartir apuntes (PDF y otros formatos) — TP2 de POO III. Django 5.2, SQLite, sin frontend build.

## Comandos

Windows-first: el venv vive en `.venv` y los `.bat` son la vía de arranque del proyecto.

```powershell
.\iniciar_servidor.bat                    # crea .venv + deps + migrate + datos iniciales + runserver
.\.venv\Scripts\python.exe manage.py test
.\.venv\Scripts\python.exe manage.py makemigrations core
```

- Preferí el intérprete del venv explícitamente (`.venv\Scripts\python.exe`) en vez de asumir un `python` global.
- Tests: runner nativo de Django, todo en `core/tests.py` (`TestCase`). Suite completa = 172 tests, ~270 s.
  Un solo test: `.\.venv\Scripts\python.exe manage.py test core.tests.PlataformaViewsTests.test_home_lists_notes_and_searches_by_subject`
- Antes de dar por terminado: `manage.py check` + `manage.py test`.
- Con `DJANGO_DEBUG=0` y una `DJANGO_SECRET_KEY` real, `manage.py check --deploy` sale limpio.
- Comandos propios: `manage.py cargar_datos_iniciales` (materias) y `manage.py generar_iconos` (PWA).
- **No hay linter, formateador ni typechecker.** Hay CI (`.github/workflows/ci.yml`) que corre `check` + `test`. No inventes comandos de `ruff`/`black`/`mypy`.
- Versiones verificadas: Python 3.12, Django 5.2.17, Pillow 12.3.0. El CI las pinea.

## Layout

- `config/` — settings y URLs raíz. `config/urls.py` sirve media solo con `DEBUG=True`.
- `core/` — la única app. `models.py`, `views.py`, `forms.py`, `urls.py`, `admin.py`, `validators.py`,
  `previews.py`, `signals.py`, `busqueda_academica.py`, `templatetags/apuntes_extras.py`,
  `management/commands/` (`cargar_datos_iniciales`, `generar_iconos`, `generar_previews`).
- `templates/` y `static/` — **en la raíz del proyecto, no dentro de `core/`** (`TEMPLATES["DIRS"]` y `STATICFILES_DIRS`).
  Bootstrap 5.3.3 + Bootstrap Icons vía CDN, no hay npm. Los `<link>`/`<script>` de CDN llevan `integrity`
  (SHA-384) + `crossorigin="anonymous"`; si actualizás una versión, recalculá el hash en vez de borrar el atributo.
  Lo propio: `static/css/app.css`, `static/js/app.js`.
- `db.sqlite3`, `media/` y `staticfiles/` están gitignored; no los commitees.

## Convenciones del proyecto

- **Código y UI en español**: identificadores (`UsuarioCustom`, `ApunteListView`, `fecha_creacion`), nombres de campos, textos de templates y mensajes.
- **Vistas genéricas de Django**, no funciones: `ApunteListView`, `ApunteCreateView`, `ApunteDetailView`, `PerfilView`, `RegistroView` en `core/views.py`, registradas en `core/urls.py` con `name=` en español snake_case.
- El autor del apunte se asigna en `ApunteCreateView.form_valid` con `form.instance.usuario = self.request.user`; nunca en el template ni en el form. `CreateView` redirige vía `Apunte.get_absolute_url()`.
- Plantillas: `{% extends "base.html" %}` con `{% block title %}` / `{% block content %}` y `{% url 'nombre' %}`.
- Renderizá campos con `{% include "includes/form_field.html" with field=field %}`. Las clases Bootstrap las pone `BootstrapFormMixin` en `core/forms.py` — no hardcodees `class="form-control"` en el template.
- **Los labels se parchean declarando el campo, no en `__init__`.** `BoundField.__init__` captura `self.label = self.field.label` en el momento de crearse, así que `self.fields["x"].label = "..."` dentro de `__init__` puede no verse en el template (que renderiza `field.label`, no `fields[...].label`). Para `password1`/`password2` hay que redeclararlos a nivel de clase con `auth_forms.SetPasswordMixin.create_password_fields(label1=..., label2=...)`: eso gana contra las `declared_fields` de `BaseUserCreationForm` y además conserva `strip=False`, el widget y los `help_text`.
- **`form_field.html` debe poner `id` en la ayuda y en el error.** El widget genera `aria-describedby="<auto_id>_helptext"` y `"<auto_id>_error"`; si los `<div>` no tienen esos ids, la referencia queda colgando y el lector de pantalla no anuncia ni la ayuda ni el error (5 referencias rotas en `/registro/` antes de arreglarlo). Con varios errores para el mismo campo, solo el primer `<div>` lleva el id.
- `{{ field.help_text|safe }}` es necesario: `password_validation` devuelve un `<ul>` de HTML. Ningún `help_text` del proyecto viene de datos del usuario, así que no es un XSSVector; si agregás uno editable, sacá el `|safe`.
- Emití confirmación con `django.contrib.messages` en `form_valid`; `base.html` ya las renderiza.
- Logout va por POST con `{% csrf_token %}` (ver `templates/base.html`). Mantenelo así.
- **Los comentarios `{# ... #}` de Django van TODO en una línea y no pueden anidar llaves.** El lexer usa `r"{#.*?#}"` y `.` no matchea `\n`: un comentario de dos líneas no se reconoce y Django lo escapa como texto literal, que aparece en el HTML renderizado (ya rompió la navbar una vez). Tampoco pongas `{#` o `#}` adentro del texto del comentario: el match corta en el primer `#}` interno y el resto se imprime. Si necesitás varias líneas, poné `{# ... #}` en cada una.

## Navbar y menú (silueta única)

La barra (`templates/base.html`) es deliberadamente mínima: marca + botón de tema +
hamburguesa. **No** usa `navbar-expand-lg` ni `collapse`: el buscador y todas las acciones
viven en un `offcanvas offcanvas-end` (`#menuPrincipal`, clase `.app-menu`) que abre el botón
con `data-bs-toggle="offcanvas"`. Nada de controles sueltos en la barra salvo los dos botones
(`.app-navbar .au-nav-btn`, vidrio translúcido). Reglas:

- Todos los controles de la barra comparten `border-radius: 999px`, `min-height: 2.5rem` y `font-weight: 600` (40px, más compactos); el resto de la página usa 2.75rem de mínimo táctil.
- El texto del CTA es tinta oscura (`#1f2130`), no `var(--au-brand)`. El CTA del menú es `btn-primary`.
- El `:focus` del buscador se re-declara en `.app-navbar .form-control:focus` porque el global usa el color de marca (indigo) sobre la barra índigo = anillo invisible.
- **Cada botón con label oculto o solo ícono necesita su `aria-label`** (el botón hamburguesa también), o el nombre accesible queda vacío.
- `#btn-instalar` conserva literal `class="btn btn-sm au-nav-btn"` porque `PwaTests` lo exige: el selector de `static/js/app.js` y el test dependen de eso. Fuera de `.app-navbar`, `.app-menu .au-nav-btn` le da el aspecto de botón outline.

## Filtros del listado

- El formulario de filtros (buscar / materia / carrera / año / orden / con video) está **una sola vez** en `templates/includes/filtros_apuntes.html`; `home.html` y `mis_apuntes.html` lo incluyen. El `action` sale de la flag `es_mis_apuntes` (la pone `MisApuntesListView`), no de un `{% url %}` duplicado.
- En escritorio es una **columna lateral pegajosa** (`<aside class="col-lg-3">` + `offcanvas-lg offcanvas-start`, tarjetas en `col-lg-9`); en móvil es un **cajón** que abre el botón "Filtros" (`d-lg-none`, con punto `.au-filtros-dot` cuando `hay_filtros`).
- Bootstrap deja el `offcanvas-lg` con `padding: 0` y `background-color: transparent !important` a partir de `lg`: por eso `.au-filtros-panel` (en `static/css/app.css`) repone el borde/tarjeta con `!important` y hace `position: sticky`.
- El selector de materias es un `<select>` **cerrado** con `<optgroup>` por año. No vuelvas a `size="8"`: era lo que empujaba las tarjetas hacia abajo.
- Los query params (`q`, `materia`, `carrera`, `anio`, `orden`, `con_video`, `privado`) no cambian el resto de la vista: no toca `core/views.py` salvo el `FiltrosApuntesMixin`.
- El checkbox **"Solo privados"** (`privado=1`) agrega `filter(es_publico=False)`. En `home` solo puede matchear los privados **propios** (o todos para staff) porque `_apuntes_visibles` ya recortó el queryset; en `mis_apuntes` lista los privados del usuario. `hay_filtros` incluye `privado`.

## Acceso al contenido (Punto de negocio)

El listado (`home`) y el detalle (`apunte_detail`) son **públicos**: los anónimos ven título, materia,
carrera, año, autor, fecha y un extracto. Lo que exige sesión se decide en
`templates/apunte_detail.html` con un `{% if user.is_authenticated %}`:

- Autenticado: descripción completa, embed de YouTube (vía `youtube_embed`), visor embebido, botón
  "Descargar archivo" y la lista de archivos adjuntos.
- Anónimo: `{{ apunte.descripcion|truncatewords:40|linebreaks }}`, la tarjeta `.au-gate` con el CTA, y
  links a `{% url 'login' %}?next={{ request.path }}` y `{% url 'registro' %}`.
- El PDF completo se muestra en el visor embebido después de la descripción para usuarios autenticados;
  la descarga sigue disponible como alternativa. La preview de la primera página no se muestra en el
  detalle. El video sigue junto a la metadata; se reemplaza por la `.au-gate` "Video bloqueado para
  visitantes" para el anónimo (por eso esa cadena no se puede borrar).

Al agregar campos al detalle, decime vos si van del lado público o del lado bloqueado, y mantené el
`{% if %}` en el template. **No** agregues `LoginRequiredMixin` a `ApunteDetailView`: el detalle es público
por diseño, el bloqueo es de contenido, no de vista. `ApunteCreateView` sí lleva `LoginRequiredMixin`
(anónimo → `302` a `/login/?next=/apuntes/nuevo/`, cubierto por `test_upload_requires_authentication`).
El gating de la descripción y del video es **de template**; el de los archivos es real en las vistas
(`ApunteArchivoView`, `ApunteArchivoVisorView`, `ArchivoAdjuntoView`, `ArchivoAdjuntoVisorView`). Ver la
advertencia de `/media/` en "Trampas".

## Visibilidad de los apuntes (público / privado)

- `Apunte.es_publico` (default `True`). Privado = solo lo ve el autor (y `is_staff`). El filtro central es
  `_apuntes_visibles(queryset, user)` en `core/views.py`: `Q(es_publico=True) | Q(usuario=user)` con sesión,
  `es_publico=True` sin sesión.
- `Apunte.es_visible_para(user)` (`core/models.py:191`) es la versión de un solo objeto; la usan
  `ApuntePreviewView` y las vistas de archivo.
- Un apunte privado de un tercero responde **404** (no 403) en detalle, preview y descarga: se comporta como
  inexistente.
- `Apunte.carrera` (FK opcional) define el año mostrado (`Apunte.anio_mostrado`); el filtro del listado
  (`FiltrosApuntesMixin`) es por **materia + año + carrera** con un botón "Limpiar filtros".

## Colecciones

- `Coleccion` = agrupación de apuntes de un usuario, con `es_publico` propio. M2M `apuntes`
  (`related_name="colecciones"`).
- `ColeccionListView` (`/colecciones/`) muestra **solo las del usuario en sesión**; `ColeccionDetailView` es
  público si `es_publico`, y una colección privada ajena da 404. `Coleccion.apuntes_visibles` filtra los
  apuntes privados cuando la colección es pública.
- `ColeccionAlternarApunteView` (`POST`, `/colecciones/<pk>/apuntes/<apunte_pk>/`) agrega/quita el apunte
  desde el detalle del apunte. `ColeccionUpdateView`/`ColeccionDeleteView` verifican dueño.
- En `apunte_detail.html` la sección "Mis colecciones" trae un form POST por colección; el `ya_lo_tiene`
  sale de un `annotate(Count("apuntes", filter=Q(apuntes__pk=apunte.pk)))` en la vista.
- **Picker al subir**: `ApunteForm` declara un campo no-modelo `colecciones` (`CheckboxSelectMultiple`); su
  queryset (las colecciones **del usuario**) lo pone `__init__` con `usuario=self.request.user` que inyecta
  `ApunteCreateView.get_form_kwargs`, y `form_valid` hace `self.object.colecciones.add(*...)` después del save.
  Es **solo de alta**: `ApunteEditForm` hace `pop("colecciones")` y no se muestra al editar (el toggle por
  colección vive en el detalle). Si el form se instancia sin `usuario`, el queryset queda vacío (sin opciones).
- `ColeccionListView` separa `colecciones_publicas` / `colecciones_privadas` y `templates/colecciones.html`
  las muestra en dos secciones con conteo; la tarjeta es `templates/includes/coleccion_card.html`
  (badge + Ver/Editar/Eliminar, **sin** `stretched-link` para no tapar los botones).
- **Buscador de colecciones**: `ColeccionListView` lee `?q=` y filtra por `titulo` o `descripcion`
  (`icontains`); `get_context_data` expone `busqueda` para conservar el valor y mostrar "Limpiar búsqueda".
- **Copiar enlace**: la tarjeta y el detalle exponen `data-copiar-enlace` con `data-url` absoluta
  (`request.build_absolute_uri`) y un `role="status"` para el feedback. El JS usa
  `navigator.clipboard.writeText` con fallback a `textarea` + `execCommand` y, si tampoco hay, `prompt`.
- **Subir apunte desde la colección**: la tarjeta (`coleccion_card.html`) y el detalle del dueño
  (`coleccion_detail.html`) traen un botón "Subir apunte a la colección" que enlaza a
  `{% url 'apunte_nuevo' %}?coleccion={{ pk }}&next={% url 'coleccion_detail' pk %}`.
  `ApunteCreateView._coleccion_destino()` lee `?coleccion=` y **solo si es del usuario**:
  `get_initial()` precarga `{"colecciones": [pk]}` (el checkbox aparece marcado) y
  `get_context_data()` expone `coleccion_destino` para el aviso de `apunte_form.html`.
  `get_success_url()` honra `?next=` **solo si `url_has_allowed_host_and_scheme` lo permite**
  (evita open redirect); si no, cae al detalle del apunte vía `get_absolute_url()`.
  Como el `<form>` de `apunte_form.html` no tiene `action`, el query string (`coleccion` + `next`)
  viaja igual al POST.

## Perfil del usuario

- `PerfilView` (`/perfil/`, `LoginRequiredMixin`) es el panel propio: `get_context_data` agrega `apuntes`
  (los del usuario en sesión) y `total_privados`. `templates/perfil.html` muestra tarjetas `.au-stat`
  (apuntes / privados / colecciones) y una lista de sus apuntes con badges Público/Privado.
- `PerfilPublicoView` (`/u/<username>/`, pública) es la vista de otro usuario (`perfil_publico.html`).
- **Eliminar la foto de perfil**: `PerfilForm` declara el campo no-modelo `eliminar_foto`
  (`BooleanField`, solo markup); se muestra como checkbox **solo si `user.foto_perfil`** existe,
  junto al avatar actual. En `PerfilEditView.form_valid` se chequea
  `request.FILES.get("foto_perfil")` y `cleaned_data["eliminar_foto"]`; si hay foto nueva o está
  marcado, se borra el archivo viejo con `default_storage.delete(self._foto_anterior)`, y si no hay
  foto nueva, `form.instance.foto_perfil = None` (vuelve a DiceBear). **La foto nueva gana** sobre
  el checkbox. `core/signals.py` también limpia archivos reemplazados/borrados.
- `PerfilForm.email` es obligatorio y único (case-insensitive; `clean_email`). La foto acepta
  JPG/JPEG/PNG/WebP y **hasta 5 MB** (`validar_tamanio_foto` en `core/validators.py`).

## Recuperación de contraseña

- Flujo estándar de Django: `/password-reset/` (`RecuperarPasswordForm`), `/password-reset/done/`,
  `/reset/<uidb64>/<token>/` (`NuevaPasswordForm`) y `/reset/done/`. Los dos forms propios solo agregan
  `BootstrapFormMixin` y labels/autofocus; la lógica sigue en `PasswordResetForm` / `SetPasswordForm`.
- `templates/registration/password_reset_subject.txt` es el asunto en español ("Restablecé tu contraseña
  en Apuntes U"). Sin ese override Django usa el asunto en inglés que trae por defecto.
- `RegistroForm.email` es **obligatorio y único** (`clean_email`); no hay constraint de DB, la validación
  vive en el form.
- Los tests de reset usan `override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")`
  y leen `mail.outbox`; no se manda correo real.

## Comentarios y calificaciones

- Un usuario califica y comenta una sola vez por apunte (`CalificacionComentario`), y **no puede calificar su
  propio apunte**. La validación vive en `CalificacionComentarioForm.clean()`.
- **El autor del comentario puede editarlo y borrarlo**, sin límite de tiempo. La edición cambia puntuación y
  texto; el borrado es definitivo (POST, sin "papelera"). Nadie más puede hacerlo: ni el autor del apunte ni
  staff. `ApunteComentarioUpdateView`/`DeleteView` filtran por `usuario=request.user` y devuelven **404** a
  terceros; la moderación se hace desde el admin.
- `CalificacionComentario.fecha_edicion` (nullable) se setea **solo si `form.has_changed()`**; el detalle muestra
  el badge "Editado" con la fecha en el `title`. Editar sin cambios no marca el comentario.
- Borrar un comentario elimina en cascada sus `Reporte` (`Reporte.comentario` es FK con `CASCADE`).
- El CRUD vive en `apunte_detail.html` (`#comentarios`), con `data-confirm` en el botón de borrar. Las rutas son
  `apunte_comentario_nuevo`, `apunte_comentario_editar` y `apunte_comentario_borrar`.

## Reportes

- `Reporte` apunta a un `apunte` **XOR** un `comentario` (CheckConstraint `reporte_apunta_a_un_solo_objeto`);
  `elemento` distingue apunte/video/comentario. El "video" es un reporte del apunte con `elemento="video"`.
  El constraint `reporte_elemento_coherente` exige que `elemento="comentario"` apunte al comentario y que
  `elemento` apunte/video apunte al apunte.
- `ReporteCreateView` valida el `tipo` contra `Reporte.Elementos.values` y, para `"video"`, exige que el apunte
  tenga una URL de YouTube válida.
- `ReporteCreateView` (`/reportes/<tipo>/<pk>/nuevo/`) exige sesión y solo reporta contenido visible (usa
  `_apuntes_visibles`). Un reporte pendiente duplicado del mismo usuario no se recrea.
- `ReporteListView` (`/reportes/`) muestra solo los reportes del usuario en sesión. La revisión (`estado`)
  es **solo por admin**.

## Archivos adjuntos

- `ArchivoApunte` = archivo extra de un apunte (`related_name="archivos_adicionales"`), con `titulo_archivo`
  y `orden`.
- Se cargan con un `modelformset_factory` (`ArchivoFormSet`) en `ApunteCreateView`/`ApunteUpdateView` vía
  `ConArchivosFormSetMixin`. En el POST el formset se ignora si falta `archivos-TOTAL_FORMS`.
- `_guardar_archivos` **debe** llamar `formset.save(commit=False)` antes de iterar `formset.deleted_objects`:
  `deleted_objects` no existe hasta ese save.
- **Máximo 5 archivos en total contando el principal** (4 adicionales). `MAX_ARCHIVOS_ADICIONALES = 4` y
  `ArchivoAdjuntoFormSet.clean()` cuentan solo filas que quedan (pk existente o archivo nuevo, sin DELETE).
  `validate_max` de Django no sirve aca porque cuenta tambien las filas marcadas para borrar.
- El formset se valida **antes** del save principal: `_formset_valido()` corre en `form_valid` y si falla
  se llama `form_invalid`, asi un quinto adjunto no crea el apunte a medias.
- `templates/apunte_form.html` envuelve las filas en `#archivos-formset` y expone un
  `<template id="archivos-vacio">` con `empty_form`; el botón `data-formset-add="archivos"` (IIFE en
  `static/js/app.js`) clona la plantilla, reemplaza `/__prefix__/g` por el índice y bumpea
  `id_archivos-TOTAL_FORMS`. Sin JS el formset base sigue funcionando (agrega de a uno). El JS deshabilita
  el botón al llegar a `MAX_NUM_FORMS`.
- Multi-formato: `.pdf, .txt, .csv, .pptx, .docx, .xlsx, .png, .jpg, .jpeg, .mp3, .mp4, .webm`. Las
  imágenes se previsualizan con Pillow; el resto muestra un ícono (`icono_archivo`). Las grabaciones
  (`es_audio` / `es_video` en `core/templatetags/apuntes_extras.py`) se embeben con `<audio>`/`<video>`
  en el detalle; el resto de tipos no embebibles va como descarga.
- Límites de peso: **10 MB** para documentos e imágenes y **45 MB** para audio/video
  (`TAMANIO_MAXIMO_GRABACION` en `core/validators.py`). `validar_tamanio_archivo` elige el límite según
  la extensión.

## Búsqueda bibliográfica externa

- `core/busqueda_academica.py`: OpenAlex (primera lista), CORE (segunda; cae a OpenAlex con
  `has_fulltext:true` si falta `CORE_API_KEY`) y OpenLibrary (libros). Todo fail-soft con `logger.warning`:
  una fuente caída no rompe la búsqueda.
- OpenLibrary usa `openlibrary.org/search.json`; los links salen de `/works/...` y el PDF de Internet
  Archive solo si `public_scan_b`.
- Contrato de cada resultado: `titulo / autores / anio / doi_url / pdf_url / fuente`.
  `BuscarAcademicoView` (`/api/buscar-academico/`, pública, name `buscar_academico`) devuelve JSON y el JS
  del modal lo renderiza.

## Accesibilidad visual (daltonismo / contraste)

- Selector `#filtro-daltonismo` en el footer de `base.html` con valores
  `normal/protanopia/deuteranopia/tritanopia/contraste/escala_grises`.
- `static/js/app.js` aplica la clase `au-vision-<valor>` al `<html>` y persiste en
  `localStorage["accesibilidad"]`; un script inline en el `<head>` la aplica **antes** del primer paint para
  evitar el flash.
- `static/css/app.css` define `html.au-vision-{protanopia,deuteranopia,tritanopia,contraste}`; los tres
  primeros usan los filtros SVG `#au-protanopia`/`#au-deuteranopia`/`#au-tritanopia` definidos en `base.html`;
  `escala_grises` aplica `grayscale(1)`.
- `AccesibilidadTests` asserta el selector, las clases CSS y el JS. Si agregás un valor, sumalo en los tres
  lugares.

## Datos iniciales

- `Apunte.materia` es obligatorio y solo se creaba desde el admin: sin materias **no se puede publicar nada**. `cargar_datos_iniciales` lo resuelve con `update_or_create`, es **idempotente** (reejecutable sin duplicar). La lista `PLAN` (`core/management/commands/cargar_datos_iniciales.py`) declara las materias por carrera, con su año en cada una; `CARRERAS` declara las 3 carreras. Correlo tras `migrate`.
- `db.sqlite3` está gitignored: un clone nuevo arranca sin datos. Corré `migrate` + `cargar_datos_iniciales` + `createsuperuser`.

## Despliegue (Render + Neon)

- `render.yaml` define el web service free: build con `collectstatic`, arranque con gunicorn y health check en `/healthz/`.
- `DATABASE_URL` apunta a PostgreSQL de **Neon (free tier)**. Usá la **connection string con pooler**; si viene con `?sslmode=require` dejala tal cual. Sin esa variable la app sigue usando SQLite. Render agrega `RENDER_EXTERNAL_HOSTNAME` a `ALLOWED_HOSTS` y `CSRF_TRUSTED_ORIGINS` automáticamente.
- Media opcional en **Supabase Storage** con bucket privado (`SUPABASE_STORAGE_BUCKET` + `SUPABASE_S3_*`); el admin recibe URLs firmadas y la app sirve los archivos por sus vistas. Copiá las credenciales S3, endpoint y región exactos desde Storage > S3 de Supabase; no asumir `us-east-1`. `SupabaseS3Storage` guarda cada carga bajo un subdirectorio aleatorio, conserva el nombre original y evita consultar `HeadObject` para comprobar colisiones. La foto de perfil usa `FotoPerfilView` (`/perfiles/<username>/foto/`), no `.url` directa. Si no se configura, la app usa el `FileSystemStorage` local.
- `STORAGES` usa WhiteNoise `CompressedStaticFilesStorage` para estáticos y S3 para media si está configurado. Las migraciones se corren desde local contra la base remota (Neon); no hay `preDeployCommand`.
- `BREVO_API_KEY` activa Anymail; `DJANGO_DEFAULT_FROM_EMAIL` debe ser un remitente verificado en Brevo.
- Keepalive: cron-job.org pega a `/healthz/` de 08:00 a 01:00. El endpoint hace `SELECT 1`, responde 503 si la base falla y queda exento de `SECURE_SSL_REDIRECT`.

## PWA (instalable en el celular)

- `static/manifest.json`, `static/js/sw.js`, `static/js/app.js`, `static/offline.html`, `static/icons/*.png`.
- El SW se sirve desde `/sw.js` con `ServiceWorkerView` (`core/views.py`) y `Service-Worker-Allowed: /`; se
  registra así en `app.js`. Registrarlo en `/static/js/sw.js` lo dejaba controlando solo `/static/js/`.
- Los iconos PNG **se generan por código**: `manage.py generar_iconos` (usa Pillow, ya dependencia). Corrélo si cambiás el color de la marca o agregás un tamaño; después commiteá los PNG.
- Para invalidar cachés tras un deploy, cambiá `CACHE_VERSION` en `static/js/sw.js`.
- El SW solo se registra en contexto seguro (https o localhost). Navegaciones van **network-only** y, si no hay
  red, caen a `offline.html`: no se cachean HTML ni páginas privadas. En desarrollo una recarga siempre trae el
  CSS fresco. Si aun así ves CSS viejo: DevTools → Application → Service Workers → Unregister.
- Selectores del botón de tema anclan en `html[data-bs-theme=...]`, **no** en `[data-bs-theme=...]`: el `<nav>` también lleva `data-bs-theme="dark"` y sin anclar en `html` los dos iconos quedan visibles.
- Botón "Instalar app": `#btn-instalar` en `templates/base.html` es la señal de que la app es una PWA, así que **se muestra siempre** (icono `bi-phone`, `aria-label` propio y `aria-describedby` a `#ayuda-instalar`). Al apretarlo **siempre se ofrece la instalación**, pero cómo depende del navegador:
  - Con `beforeinstallprompt` capturado: va al prompt nativo y se oculta el botón si lo aceptaron. El evento es de un solo uso: después de `prompt()` el navegador lo descarta.
  - El evento puede tardar en dispararse: el click espera `MS_ESPERA_EVENTO` (1200 ms) antes de rendirse. Sin esa carrera, apretar apenas carga la caía en el aviso manual aunque el prompt esté por llegar.
  - iOS Safari nunca lo dispara: sale `.au-toast-instalar` con el camino manual (Compartir > Agregar a pantalla de inicio).
  - Si el evento llega con el popup abierto, `pintarPopup()` lo repinta y aparece el botón `data-accion="instalar"`, que sí dispara el prompt real.
- El popup de instalación va **anclado con `position: fixed`** abajo a la derecha: insertado en el flujo del `header` empujaba la página y se veía feo. Se cierra solo a los `MS_POPUP` (8000 ms), con una barra de cuenta regresiva; el botón de cerrar es `data-accion="cerrar"`. Los clicks se atienden por **delegación** en el popup, no en cada botón, porque el cuerpo se repinta cuando llega el evento.
- **El tiempo en milisegundos vive solo en el JS**: `MS_POPUP` se pasa al CSS como `--au-toast-duracion` para que la barra y el auto-cierre no se desincronicen.
- El `preventDefault()` en `beforeinstallprompt` es **obligatorio**: sin él el navegador muestra su propio minibanner y el botón nunca dispara.
- `ocultar()` corre cuando `display-mode: standalone` o con el evento `appinstalled`.
- `PwaTests` es la red de seguridad de esto: asserta que el botón no arranque con `d-none`, que tenga nombre accesible, que el popup sea `position: fixed` sin `margin`, que `/sw.js` se sirva desde la raíz con `Service-Worker-Allowed: /` y que `CACHE_VERSION` sea `"v9"`. Si tocás el SW o el template sin bumpear la versión, los teléfonos ya instalados siguen viendo la versión vieja.
- **La PWA web es suficiente** para el alcance del TP: instalable desde Chrome (Android) y Safari (iOS) sin
  build ni tienda. Si algún día se pide un `.apk`, es un paso aparte con Bubblewrap/TWA y **requiere un
  dominio HTTPS público** para que Google valide el asset link; no se puede empaquetar apuntando a
  `localhost` o a la red del facultad.

## Trampas

- `AUTH_USER_MODEL = "core.UsuarioCustom"`. Cambiar el modelo de usuario o sus campos requiere migración nueva; borrar migraciones de `core` rompe la DB.
- Agregar un campo a un modelo NO crea la migración solo. Siempre `makemigrations core` junto al cambio de `models.py` (el CI corre `makemigrations --check` y falla si te olvidaste).
- El listado pagina de a 12 (`PUNTOS_POR_PAGINA`). En el template nunca llames `page_obj.previous_page_number` / `next_page_number` sin `{% if page_obj.has_previous %}` / `has_next %}`: si no existen esas páginas, Django lanza `EmptyPage` y el 500 revienta la vista. La fila de páginas se arma con `{% rango_paginacion %}` (en `apuntes_extras.py`), que deja primera/última y un entorno de la actual en vez de cientos de botones. El bloque reusable está en `templates/includes/paginacion.html`; `home`, `mis_apuntes`, perfiles y reportes paginan de a 12. En `perfil`/`perfil_publico` el total sale de `total_apuntes`, no de `apuntes|length` (que ahora es solo la página).
- La conversión de URL de YouTube a embed vive en el filtro `youtube_embed` de `core/templatetags/apuntes_extras.py`, no en las vistas.
- `settings.py` lee `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `DJANGO_LOG_LEVEL` y `DJANGO_SECURE_PROXY_HEADER` del entorno. No hay `.env` automático: exportá las variables (ver `.env.example`). Con `DEBUG=0` se activan `SECURE_SSL_REDIRECT`, cookies seguras y HSTS; **si falta `DJANGO_SECRET_KEY` la app no arranca** (`ImproperlyConfigured`) en vez de usar la clave de desarrollo.
- `SECURE_PROXY_SSL_HEADER` es indispensable detrás de nginx/Cloudflare: sin él, `SECURE_SSL_REDIRECT` genera un loop de redirecciones.
- **En producción `media/` NO se sirve**: `config/urls.py` solo lo expone con `DEBUG=True`, así que el botón "Descargar archivo" da 404. Hay que servir `/media/` y `/static/` desde el servidor web (nginx). Alternativa: agregar WhiteNoise.
- **El bloqueo del PDF ya no es solo de template**: `ApunteArchivoView` es el gating real (`LoginRequiredMixin` + `FileResponse`). Lo que sigue abierto es la ruta cruda: con `DEBUG=True`, `config/urls.py` sirve `/media/apuntes_pdf/...` a cualquiera que la conozca. Para que se sostenga en producción, serví `/media/` con `auth_request` o almacenamiento privado + URLs firmadas.
- El service worker **no cachea HTML**: las navegaciones van a la red y solo caen a `offline.html` sin conexión. No hay `CACHE_NAVEGACION`; si agregás caché de páginas, excluí `/apuntes/` y las rutas privadas, y bumpeá `CACHE_VERSION`.
- Con `DEBUG=True` Django muestra su 404 técnica y **ignora `templates/404.html`**. Para revisar el 404 real probalo con `DEBUG=False`.
- `Apunte.archivo` acepta PDF y otros formatos (`.pdf, .txt, .csv, .pptx, .docx, .xlsx, .png, .jpg, .jpeg, .mp3, .mp4, .webm`) hasta 10 MB (45 MB para audio/video) (`core/validators.py`, `TAMANIO_MAXIMO_ARCHIVO` / `TAMANIO_MAXIMO_GRABACION`; `TAMANIO_MAXIMO_PDF` queda como alias). `apuntes_publicados`, `apuntes`, `calificaciones` son los `related_name` de los FKs. `related_name` solapado = `ImproperlyConfigured` al arrancar.
- `ALLOWED_HOSTS` incluye `testserver` por default porque los tests lo necesitan como header.
- **El proyecto vive dentro de OneDrive y SQLite sincronizado por OneDrive se puede corromper.** Si `check` falla con "database is locked" o `integrity_check` no da `ok`, mové el repo fuera de OneDrive o el `db.sqlite3` a otra carpeta.
- El runner de tests corre con `DEBUG=False`, así que **no** sirve `media/`: un test que GETee `apunte.archivo.url` necesita `override_settings(DEBUG=True)` y debe leer `streaming_content`, no `content`.

## Tests

- La suite aísla el filesystem: `DatosDePruebaMixin` (en `core/tests.py`) levanta un `MEDIA_ROOT` temporal por clase con `override_settings`. Ningún test escribe en `media/` real — mantenelo así si agregás tests.
- No borres archivos de `media/` con `assert` sobre rutas: usá `SimpleUploadedFile` y el `MEDIA_ROOT` temporal.
- Tests del gating (en `PlataformaViewsTests`): `test_anonimo_ve_la_lista_de_apuntes`, `test_anonimo_ve_el_detalle_sin_el_contenido_bloqueado` (asserta `assertNotContains` de `apunte.archivo.url`, `<iframe`, `youtube-nocookie.com`, y `assertContains` de "Descargar archivo"), `test_anonimo_solo_ve_un_extracto_de_la_descripcion`, `test_autenticado_ve_el_detalle_con_la_descarga_habilitada`, `test_autenticado_ve_el_video_embebido`.
- Tests del acceso (en `PlataformaViewsTests`): `test_login_creates_session_and_honors_next`, `test_login_with_wrong_password_does_not_open_session`, `test_login_page_disables_native_validation`, `test_registration_password_labels_stay_spanish_with_errors`, `test_form_fields_expose_the_ids_aria_describedby_points_to`. El del login faltaba: sin él los dos bugs de arriba entraron sin que nada los delatara.
- `test_detail_embeds_supported_youtube_url_and_offers_download` **requiere `force_login`**: asserts del embed + descarga, y el embed ya no se renderiza para anónimos.
- Ojo con `assertContains(response, "Iniciar sesión")`: el template usa el carácter real, no `&oacute;`. Con entidades HTML el assert falla aunque el texto se vea bien en el navegador.
- **`PlantillasSanidadTests.test_no_hay_comentarios_django_multilinea`**: escanea todos los `.html` de `templates/` y falla si alguna línea abre `{#` sin cerrarla. Es la red de seguridad del lexer; no lo borres.
- `test_el_html_renderizado_no_muestra_sintaxis_de_template` pide `home`, `login` y `registro` y verifica que el HTML no contenga `{#`, `#}` ni `{%`.
- `ComentarioAutorTests` cubre el CRUD de comentarios: autor edita/borra, tercero y staff reciben 404, GET a
  borrar da 405, editar sin cambios no setea `fecha_edicion`, no se puede autocalificar ni comentar un apunte
  privado ajeno, y el borrado elimina los reportes en cascada.
- `PwaTests.test_el_service_worker_se_sirve_desde_la_raiz` verifica `/sw.js` y `Service-Worker-Allowed: /`.

## Git

- Rama de trabajo: `main`.
- Commits en conventional-commit y **en español**: `feat: agrega búsqueda por materia`, `fix: ...`. Solo commiteá si el usuario lo pide.
- **Regla de `.gitattributes`**: en la última coincidencia gana. `*.bat text eol=crlf` seguido de `*.bat -text` se anula: los `.bat` quedan como binarios. No pongas las dos.
- **`.gitignore` gana la última coincidencia también**: una línea `!.env.example` seguida de otra `.env.example` deja el archivo ignorado. No repitas la regla al final.
- `abrir_opencode.bat` es personal: está des-trackeado (`git rm --cached`) y listado en `.gitignore`. Sigue en el disco pero nunca se sube.
- `AGENTS.md` **sí se versiona**: no lo pongas en `.gitignore`. Es documentación de convenciones y cualquier agente que clone el repo lo necesita.
- Los `__pycache__/*.pyc` estuvieron trackeados por un commit roto; ya se des-trackearon. No los vuelvas a agregar: ensucian el diff con binarios y rompen las herramientas que parsean el repo.
- `core.autocrlf=true` con `core.safecrlf=false`: sin esto, `git add` escupe `LF will be replaced by CRLF` y, si `safecrlf` estuviera en `true`, aborta el commit con `fatal: CRLF would be replaced by LF`.

## Plan de estudios (carreras y materias)

- `Materia` tiene una M2M `carreras` a través de `MateriaEnCarrera(anio)`: el mismo código puede estar en
  varias carreras con distinto año (ej. `PR` en 1, 2 y 2). `Materia.anio_referencia` guarda el año canónico
  (usado para ordenar el select) y `Materia.anio_en_carrera(carrera)` devuelve el año específico o `None`.
  `Carrera` son 3: Licenciatura (51 materias), Redes (25) y Web (26).
- Las listas viven en `core/management/commands/cargar_datos_iniciales.py` (`CARRERAS` + `PLAN`, con
  `(codigo, nombre, anio)` por carrera). Cambialas ahí y corré `manage.py cargar_datos_iniciales`.
- **Reutilizá los códigos que ya existen** (`ALG`, `POO1/2/3`, `BD`, `BD2`, `SO`, `ANALISIS`, `REDES`, ...) en vez de
  crear otros: el comando usa `update_or_create` con el código como clave, así que renombrar un código
  huérfano el apunte que lo apunta.
- `--limpiar` borra solo las materias fuera de la lista **con 0 apuntes** y avisa por stdout las que tienen
  apuntes sin borrarlas. Nunca borra una materia con apuntes aunque esté fuera del plan.
- El select de `ApunteForm` arma los optgroups **en `__init__`** leyendo el queryset: `choices` se
  sobreescribe con `[(etiqueta_año, [(pk, nombre), ...]), ...]`. El `label_from_instance` ya no alcanza
  para grouping, y poner el año en cada opción es redundante con el encabezado del grupo.
- El **año mostrado** de un apunte sale de `Apunte.anio_mostrado`: el año de la materia en la carrera del
  apunte, con fallback a `Materia.anio_referencia` si no hay carrera (ver `core/models.py:187`).

## Preview del PDF

- `Apunte.preview_pdf` es un `ImageField` con `upload_to="previews/"`. `core/previews.py` renderiza la
  **página 1** con pypdfium2 + Pillow y la deja en PNG de 900px de ancho.
- **Todo falla blando**: `generar_preview` devuelve `False` con un `logger.warning` si el PDF está
  corrupto, protegido o la librería no está. Publicar un apunte nunca depende de la preview.
- `ApuntePreviewView` (pública) sirve los **bytes** del PNG con `preview_bytes()`, no la URL del campo.
  Por eso el gating no depende de que `/media/` esté servido.
- El nombre del archivo lleva `secrets.token_hex(8)`. `borrar_preview_anterior` lo borra del disco antes
  de generar uno nuevo: cambiar el PDF no puede dejar la imagen de la página anterior dando vueltas.
- En `ApunteUpdateView` la preview se regenera **solo si se subió un PDF nuevo**. Sin esa guarda, editar
  el título re-renderiza la imagen innecesamente.
- La preview se sigue generando y su ruta pública sigue disponible, pero no se presenta en el detalle;
  allí el usuario autenticado puede leer el PDF completo en el visor junto a la descripción.
- Tests: el `PDF` de `core/tests.py` **no es un PDF válido**, así que `generar_preview` devuelve `False` a
  propósito y eso es lo que asserta `test_generar_preview_no_rompe_con_un_pdf_invalido`. Para probar el
  camino feliz, `_escribir_pdf_valido` arma un PDF de una página a mano (xref incluido) y se sube primero
  un archivo cualquiera: `apunte.archivo.path` levanta `ValueError` si el `FieldFile` no tiene nombre.
- Para los apuntes ya cargados: `manage.py generar_previews` (idempotente, `--rehacer` regenera).

## Gating de los archivos y del video

- El listado y el detalle son públicos. Lo bloqueado es **contenido**, y se decide en el template.
- El botón "Descargar archivo" **sí aparece para el anónimo, deshabilitado**, con `aria-describedby` apuntando
  al texto "Requiere iniciar sesión". Es una decisión de producto: el visitante tiene que ver que el apunte
  es descargable y que le falta iniciar sesión. Lo que no puede ver es la URL.
- El archivo principal ya **no** se enlaza a `{{ apunte.archivo.url }}`: pasa por `ApunteArchivoView`
  (`LoginRequiredMixin` + `FileResponse`, name `apunte_descargar`). El visor embebido es
  `ApunteArchivoVisorView` (`apunte_visor`); los archivos adicionales usan `ArchivoAdjuntoView` /
  `ArchivoAdjuntoVisorView` (`archivo_descargar` / `archivo_visor`). Todos exigen sesión.
- En desarrollo `config/urls.py` sigue sirviendo `MEDIA_URL` con `DEBUG=True`, así que `/media/apuntes_pdf/...`
  es un GET servible si alguien conoce la ruta. Para que el bloqueo se sostenga en producción, serví
  `/media/` con `auth_request` o con almacenamiento privado + URLs firmadas.
- El anónimo sin video no ve ninguna tarjeta de bloqueo: la sección solo aparece si `apunte.url_youtube`.

## CI

- `.github/workflows/ci.yml` corre en cada push a `desarrollo`/`main`: `pip install -r requirements.txt`,
  `check`, `makemigrations --check --dry-run`, `test`, `check --deploy`.
- **Instalá dependencias en `requirements.txt`, no en el workflow.** Las versiones están pineadas ahí
  (Django 5.2.17, Pillow 12.3.0, pypdfium2 5.14.0). Si el workflow lista paquetes a mano, agregar una
  dependencia al proyecto rompe el CI con `ModuleNotFoundError` aunque en local ande todo bien.
- `settings.py` tiene `CORRIENDO_TESTS = "test" in sys.argv` y `SECURE_SSL_REDIRECT = not DEBUG and not
  CORRIENDO_TESTS`. **Sin ese guard el CI estaba rojo en cada push**: el job exporta `DJANGO_DEBUG=0`, y el
  cliente de tests de Django habla http, así que `SecurityMiddleware` devolvía 301 en cada GET y ningún
  assert de `status_code 200` se cumplía. El guard apaga **solo** el redirect; cookies seguras y HSTS
  siguen igual (`EntornoDeTestsTests` lo verifica con un subproceso).
- `DJANGO_SECRET_KEY` del CI tiene que tener 50+ caracteres o `check --deploy` avisa con `security.W009`.
  Sale con código 0 igual, pero queda limpio.

## Pendiente (no es bug)

- **`CORE_API_KEY` no configurada**: `core/busqueda_academica.py` usa OpenAlex como fuente principal y, sin key, la segunda búsqueda cae a OpenAlex con `filter=has_fulltext:true` + un `logger.warning` único. Al obtener la key en https://core.ac.uk/services/api, exportar `CORE_API_KEY` en el entorno y el código la usará automáticamente.

## Trampas de las features agregadas (leelas antes de tocar esto)

- **`EsAutorMixin` necesita `get_test_func`.** `UserPassesTestMixin` busca un metodo llamado `test_<NombreDeLaClaSE>`; como el mixin se llama `EsAutorMixin`, un `test_es_autor` no se encuentra solo y `get_test_func` levanta `NotImplementedError` en **todas** las vistas de autor (editar, borrar). Devolver `return self.test_es_autor` a mano.
- **`{% if n <= promedio %}` no funciona en un template.** `n` sale de iterar `"12345"` (un caracter) y `promedio` es un float: la comparacion nunca se cumple y todas las estrellas salen vacias. `_estrellas()` en `core/views.py` devuelve los indices llenos y `ApunteDetailView` expone `estrellas_rango = range(1, 6)`; el template usa `{% for n in estrellas_rango %}{% if n in estrellas_promedio %}`.
- **`{{ promedio }}` sale como `3,5` en `es-ar`.** Si un test o un CSV necesita el punto decimal, `{{ promedio|unlocalize }}` con `{% load l10n %}`.
- **`CORRIENDO_TESTS` se evalúa en `settings.py` al importar**, no en cada acceso a `settings`. Un `override_settings(DEBUG=False)` en un test NO cambia `SECURE_SSL_REDIRECT`: el valor ya quedó calculado con `sys.argv` de la invocación. `EntornoDeTestsTests` arranca subprocesos con `DJANGO_DEBUG=0` y `sys.argv` parcheado justamente para medir lo que ve el CI.
- **`preview_pdf` es un `ImageField` sobre un PNG generado, no un upload.** Por eso en los tests hay que escribir un PDF válido a mano (`_escribir_pdf_valido`) para probar el camino feliz: el `PDF` constante de la suite es un texto cualquiera y `generar_preview` devuelve `False` a propósito.
- **`BootstrapFormMixin` consulta `self.errors` dentro de su `__init__`.** Eso dispara `full_clean()` -> `clean()` de tu form **antes** de que termines el `__init__`. Si tu `clean()` usa un atributo propio, asignalo antes de llamar a `super().__init__()` o el atributo todavia no existe.
- **El picker de `colecciones` de `ApunteForm` tiene que recortar el queryset dentro de `full_clean()`.** Angostar `self.fields["colecciones"].queryset` después de `super().__init__()` es tarde: cuando `BootstrapFormMixin` consulta `self.errors` ya corrió la validación con el queryset vacío declarado y cualquier pk elegida se rechaza ("not a valid value"). Por eso `ApunteForm.__init__` guarda `self._usuario` **antes** del `super()` y `full_clean()` llama a `_ajustar_colecciones()` antes de `super().full_clean()`.
- **`CalificacionComentarioForm` recibe `apunte` y `usuario` por keyword** desde `ApunteComentarioCreateView.get_form_kwargs`. No accomplishes lo mismo poniendo el apunte en `instance`: `clean()` corre antes de que `form_valid` lo asigne y el chequeo de "ya calificaste" no encontraria nada. Al editar, `clean()` excluye `self.instance.pk` para que el propio comentario no se cuente como duplicado.
- **El campo DELETE del formset se agrega tarde.** `BootstrapFormMixin` dispara `full_clean()` en el `__init__` de cada form, antes de que `BaseModelFormSet.add_fields` agregue `DELETE`. El form queda cacheado como válido sin ese campo y marcar "borrar" no hace nada. Por eso `ArchivoAdjuntoFormSet.full_clean()` resetea `form._errors` antes de llamar a `super().full_clean()`. No borres ese override.
- **No agregues `Content-Disposition` a mano en las descargas.** `FileResponse(as_attachment=True)` ya genera el header RFC 5987 (`filename*=utf-8''...`) para nombres con acentos; duplicarlo rompe el nombre. El MIME de `.webm` en Windows puede salir mal, por eso `_contenido_para_tipo` tiene `TIPOS_MEDIA` explícito.
- El toggle de ojo de las contrasenas vive en `static/js/app.js`: envuelve cada `input[type=password]` en un `.input-group` y agrega el boton. Usa `data-password-toggleSetup` para no duplicarlo.
- **`PerfilForm` no expone `username`**: el nombre de usuario no se cambia desde el perfil.
- **`cleaned_data["foto_perfil"]` no sirve para saber si se subió una foto nueva.** `FileField.clean(data, initial)`
  usa la foto que ya existe como `initial`, así que sin subir nada devuelve la vieja (y sería "verdadero").
  Para distinguir, mirá `request.FILES.get("foto_perfil")` (ver `PerfilEditView.form_valid`). Y el nombre
  del archivo viejo hay que capturarlo en `post()` **antes** del `is_valid()`, porque `full_clean()` ya
  pisa `instance.foto_perfil`.
