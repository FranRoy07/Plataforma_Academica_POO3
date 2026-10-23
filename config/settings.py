"""Settings for the academic notes sharing platform.

La configuracion se lee de variables de entorno para no depender de un archivo
versionado. Los valores por defecto son seguros para desarrollo local.
"""

import logging
import os
import sys
from pathlib import Path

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

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "").strip()
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "django-insecure-clave-de-desarrollo-cambiar-en-produccion"
    else:
        raise ImproperlyConfigured(
            "DJANGO_SECRET_KEY es obligatoria cuando DJANGO_DEBUG=0."
        )

ALLOWED_HOSTS = _lista("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1],testserver")

CSRF_TRUSTED_ORIGINS = _lista("DJANGO_CSRF_TRUSTED_ORIGINS")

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

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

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
CORRIENDO_TESTS = "test" in sys.argv

SECURE_SSL_REDIRECT = not DEBUG and not CORRIENDO_TESTS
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
EMAIL_PORT = os.environ.get("DJANGO_EMAIL_PORT", "")
EMAIL_HOST_USER = os.environ.get("DJANGO_EMAIL_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("DJANGO_EMAIL_PASSWORD", "")
EMAIL_USE_TLS = os.environ.get("DJANGO_EMAIL_USE_TLS", "") == "1"
DEFAULT_FROM_EMAIL = os.environ.get(
    "DJANGO_DEFAULT_FROM_EMAIL", "Apuntes U <no-reply@facultad.local>"
)

if EMAIL_HOST and EMAIL_HOST_USER and EMAIL_HOST_PASSWORD:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
    if not DEBUG:
        logger = logging.getLogger("config.settings")
        logger.warning(
            "Faltan DJANGO_EMAIL_HOST/USER/PASSWORD: la recuperacion de contrasena "
            "se imprimira en consola y no llegara a ningun buzon."
        )