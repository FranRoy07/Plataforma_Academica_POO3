"""Settings for the academic notes sharing platform.

La configuracion se lee de variables de entorno para no depender de un archivo
versionado. Los valores por defecto son seguros para desarrollo local.
"""

import logging
import os
import sys
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def _flag(nombre, defecto=False):
    """Lee un booleano desde el entorno ('1', 'true', 'on', 'yes')."""
    valor = os.environ.get(nombre)
    if valor is None:
        return defecto
    return valor.strip().lower() in {"1", "true", "on", "yes", "si"}


def _lista(nombre, defecto=""):
    """Lee una lista separada por comas desde el entorno."""
    return [item.strip() for item in os.environ.get(nombre, defecto).split(",") if item.strip()]


DEBUG = _flag("DJANGO_DEBUG", defecto=True)
CORRIENDO_TESTS = "test" in sys.argv

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "").strip()
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "django-insecure-clave-de-desarrollo-cambiar-en-produccion"
    else:
        raise ImproperlyConfigured(
            "DJANGO_SECRET_KEY es obligatoria cuando DJANGO_DEBUG=0."
        )

RENDER_EXTERNAL_HOSTNAME = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()

ALLOWED_HOSTS = _lista("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1],testserver")
if RENDER_EXTERNAL_HOSTNAME and RENDER_EXTERNAL_HOSTNAME not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)

CSRF_TRUSTED_ORIGINS = _lista("DJANGO_CSRF_TRUSTED_ORIGINS")
if RENDER_EXTERNAL_HOSTNAME:
    origen_render = f"https://{RENDER_EXTERNAL_HOSTNAME}"
    if origen_render not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(origen_render)

# API key de CORE (https://core.ac.uk/services/api). Sin key, la busqueda
# academica usa OpenAlex con texto completo como segunda fuente.
CORE_API_KEY = os.environ.get("CORE_API_KEY", "")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "core.apps.CoreConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()

# PostgreSQL remoto (Neon recomendado). Usa la connection string con pooler
# y, si viene con ?sslmode=require, dj-database-url lo respeta. Neon requiere
# SSL; con DEBUG=False ssl_require queda True.
if DATABASE_URL and not CORRIENDO_TESTS:
    DATABASES = {
        "default": dj_database_url.parse(
            DATABASE_URL,
            conn_max_age=600,
            conn_health_checks=True,
            ssl_require=not DEBUG,
        )
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

LANGUAGE_CODE = "es-ar"
TIME_ZONE = "America/Argentina/Buenos_Aires"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

# En desarrollo y tests no hay collectstatic: WhiteNoise resuelve los estaticos
# por finders. En produccion usa exclusivamente STATIC_ROOT.
WHITENOISE_AUTOREFRESH = DEBUG or CORRIENDO_TESTS
WHITENOISE_USE_FINDERS = DEBUG or CORRIENDO_TESTS

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# Supabase Storage expone una API compatible con S3. El bucket es privado: la
# app sirve los archivos por sus vistas y el admin recibe URLs firmadas.
SUPABASE_STORAGE_BUCKET = os.environ.get("SUPABASE_STORAGE_BUCKET", "").strip()

if SUPABASE_STORAGE_BUCKET and not CORRIENDO_TESTS:
    faltantes = [
        nombre
        for nombre, valor in {
            "SUPABASE_S3_ACCESS_KEY_ID": os.environ.get(
                "SUPABASE_S3_ACCESS_KEY_ID", ""
            ),
            "SUPABASE_S3_SECRET_ACCESS_KEY": os.environ.get(
                "SUPABASE_S3_SECRET_ACCESS_KEY", ""
            ),
            "SUPABASE_S3_ENDPOINT_URL": os.environ.get(
                "SUPABASE_S3_ENDPOINT_URL", ""
            ),
            "SUPABASE_S3_REGION": os.environ.get("SUPABASE_S3_REGION", ""),
        }.items()
        if not valor.strip()
    ]
    if faltantes:
        raise ImproperlyConfigured(
            "Faltan variables de Supabase Storage: " + ", ".join(faltantes)
        )

    STORAGES["default"] = {"BACKEND": "core.storage.SupabaseS3Storage"}
    AWS_STORAGE_BUCKET_NAME = SUPABASE_STORAGE_BUCKET
    AWS_ACCESS_KEY_ID = os.environ.get("SUPABASE_S3_ACCESS_KEY_ID", "")
    AWS_SECRET_ACCESS_KEY = os.environ.get("SUPABASE_S3_SECRET_ACCESS_KEY", "")
    AWS_S3_ENDPOINT_URL = os.environ.get("SUPABASE_S3_ENDPOINT_URL", "")
    AWS_S3_REGION_NAME = os.environ["SUPABASE_S3_REGION"].strip()
    AWS_S3_ADDRESSING_STYLE = "path"
    AWS_S3_SIGNATURE_VERSION = "s3v4"
    AWS_DEFAULT_ACL = None
    AWS_S3_FILE_OVERWRITE = False
    AWS_QUERYSTRING_AUTH = True
    AWS_QUERYSTRING_EXPIRE = 3600
    AWS_S3_USE_SSL = True
    AWS_S3_VERIFY = True

AUTH_USER_MODEL = "core.UsuarioCustom"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "home"
LOGOUT_REDIRECT_URL = "home"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Endurecimiento para produccion -------------------------------------
# Solo se activan cuando DEBUG esta apagado: en desarrollo annoying rompe el flujo.

# CORRIENDO_TESTS: el cliente de pruebas de Django habla HTTP, no HTTPS. Con
# SECURE_SSL_REDIRECT prendido, TODA peticion de la suite devuelve 301 y ningun
# assert de status_code 200 se cumple. El CI exporta DJANGO_DEBUG=0, asi que sin
# este guard el build se pone rojo en cada push por una variable de entorno que
# no tiene nada que ver con el codigo. Se apaga SOLO el redirect: el resto del
# endurecimiento sigue igual, y `check --deploy` no lo ve afectado porque nunca
# corre bajo la suite.
SECURE_SSL_REDIRECT = not DEBUG and not CORRIENDO_TESTS
SECURE_REDIRECT_EXEMPT = [r"^healthz/$"]
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_HSTS_SECONDS = 0 if DEBUG else 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = not DEBUG
SECURE_HSTS_PRELOAD = not DEBUG
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

# Detras de un proxy inverso (nginx, Cloudflare) Django ve HTTP en todas las
# peticiones: sin esto, SECURE_SSL_REDIRECT genera un loop de redirecciones.
# Ajustar DJANGO_SECURE_PROXY_HEADER si el proxy usa otro nombre de cabecera.
DJANGO_SECURE_PROXY_HEADER = os.environ.get(
    "DJANGO_SECURE_PROXY_HEADER", "HTTP_X_FORWARDED_PROTO"
).strip()
if DJANGO_SECURE_PROXY_HEADER:
    nombre_cabecera = DJANGO_SECURE_PROXY_HEADER
    if not nombre_cabecera.startswith("HTTP_"):
        nombre_cabecera = "HTTP_" + nombre_cabecera.upper().replace("-", "_")
    SECURE_PROXY_SSL_HEADER = (nombre_cabecera, "https")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "simple": {"format": "[{levelname}] {name}: {message}", "style": "{"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "simple"},
    },
    "root": {"handlers": ["console"], "level": os.environ.get("DJANGO_LOG_LEVEL", "INFO")},
    "loggers": {
        "django.security": {"handlers": ["console"], "level": "WARNING", "propagate": False},
        "django.request": {"handlers": ["console"], "level": "ERROR", "propagate": False},
    },
}

# --- Envio de correo (recuperacion de contrasena) -------------------------
# En desarrollo el backend de consola imprime el email en la terminal, asi el
# enlace de recuperacion se puede usar sin configurar ningun SMTP: costo cero.
# Para produccion se lee del entorno; si falta algo se cae a consola y se avisa
# con un warning, porque en silencio el enlace nunca llegaria a nadie.
EMAIL_HOST = os.environ.get("DJANGO_EMAIL_HOST", "")
_puerto_email = os.environ.get("DJANGO_EMAIL_PORT", "587").strip()
EMAIL_PORT = int(_puerto_email) if _puerto_email else 587
EMAIL_HOST_USER = os.environ.get("DJANGO_EMAIL_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("DJANGO_EMAIL_PASSWORD", "")
EMAIL_USE_TLS = _flag("DJANGO_EMAIL_USE_TLS", True)
EMAIL_TIMEOUT = 10
DEFAULT_FROM_EMAIL = os.environ.get(
    "DJANGO_DEFAULT_FROM_EMAIL", "Apuntes U <no-reply@facultad.local>"
)

BREVO_API_KEY = os.environ.get("BREVO_API_KEY", "").strip()

if BREVO_API_KEY:
    EMAIL_BACKEND = "anymail.backends.brevo.EmailBackend"
    ANYMAIL = {"BREVO_API_KEY": BREVO_API_KEY}
elif EMAIL_HOST and EMAIL_HOST_USER and EMAIL_HOST_PASSWORD:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
    if not DEBUG:
        logger = logging.getLogger("config.settings")
        logger.warning(
            "Faltan BREVO_API_KEY o DJANGO_EMAIL_HOST/USER/PASSWORD: la "
            "recuperacion de contrasena se imprimira en consola y no llegara "
            "a ningun buzon."
        )
