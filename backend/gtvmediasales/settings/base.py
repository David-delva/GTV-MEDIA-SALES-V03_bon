# backend/gtvmediasales/settings/base.py
"""Réglages communs (dev et prod). Voir dev.py et prod.py."""

from gtvmediasales.env import (
    BASE_DIR,
    get_bool,
    get_int,
    get_list,
    get_secret_key,
    get_str,
)

SECRET_KEY = get_secret_key()

ALLOWED_HOSTS = get_list("ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = get_list("CSRF_TRUSTED_ORIGINS")
CORS_ALLOWED_ORIGINS = get_list(
    "CORS_ALLOWED_ORIGINS"
)  # lu par core.middleware.CorsMiddleware (dev : http://localhost:5173)
TRUST_PROXY = get_bool("TRUST_PROXY", False)  # lu par le limiteur de tentatives (IP client)

# Espace visiteur public (partie L)
PUBLIC_SITE_URL = get_str("PUBLIC_SITE_URL", "http://localhost:5173").rstrip(
    "/"
)  # liens des e-mails
TRACKING_TOKEN_TTL_DAYS = get_int("TRACKING_TOKEN_TTL_DAYS", 30)  # durée de vie du lien de suivi
EXPIRY_REMINDER_DAYS = get_int(
    "EXPIRY_REMINDER_DAYS", 3
)  # rappel envoyé N jours avant l'expiration
DEFAULT_FROM_EMAIL = get_str("DEFAULT_FROM_EMAIL", "GTV Media Sales <no-reply@localhost>")


# E-mails de la messagerie et des paiements : envoyés hors de la requête (réponse immédiate)
EMAIL_ASYNC = get_bool("EMAIL_ASYNC", True)


def smtp_mailers() -> dict:
    """Transport SMTP réel, piloté par les variables EMAIL_* (voir .env.example)."""
    return {
        "default": {
            "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
            "OPTIONS": {
                "host": get_str("EMAIL_HOST"),
                "port": get_int("EMAIL_PORT", 587),
                "username": get_str("EMAIL_HOST_USER"),
                "password": get_str("EMAIL_HOST_PASSWORD"),
                "use_tls": get_bool("EMAIL_USE_TLS", True),
                "use_ssl": get_bool("EMAIL_USE_SSL", False),
                "timeout": 15,
            },
        },
    }


INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "rest_framework",
    # Apps du projet
    "core",
    "accounts",
    "catalog",
    "pricing",
    "audience",
    "scoring",
    "crm",
    "projects",
    "assistant",
    "quotes",
    "billing",
    "portal",
    "api",
]

AUTH_USER_MODEL = "accounts.User"

MIDDLEWARE = [
    "core.middleware.CorsMiddleware",  # dev : frontend Vite :5173 -> Django :8000 (inactif si CORS_ALLOWED_ORIGINS est vide)
    "django.middleware.security.SecurityMiddleware",
    "core.middleware.NoStoreAuthMiddleware",  # H7 : Cache-Control no-store sur /api/auth/*
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "gtvmediasales.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "gtvmediasales.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": get_str("DB_HOST", "localhost"),
        "PORT": get_str("DB_PORT", "5432"),
        "NAME": get_str("DB_NAME", "gtv_media_sales"),
        "USER": get_str("DB_USER", "postgres"),
        "PASSWORD": get_str("DB_PASSWORD"),
    }
}

# Mots de passe : Argon2 en premier, PBKDF2 conservé pour relire d'éventuels hash existants
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Sessions en base, durée 8 h par défaut (remplace JWT_EXPIRES_IN)
SESSION_ENGINE = "django.contrib.sessions.backends.db"
SESSION_COOKIE_AGE = get_int("SESSION_COOKIE_AGE_HOURS", 8) * 3600
SESSION_SAVE_EVERY_REQUEST = False  # session fixe de 8 h, non prolongée par l'activité (Q4)
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"

# Cache (limiteur de tentatives de connexion). LocMem = un seul processus : suffisant en dev.
# La production passe au cache en base, partagé entre workers : voir prod.py.
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

LANGUAGE_CODE = "fr"
TIME_ZONE = "Africa/Libreville"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ── API REST (partie H) ──────────────────────────────────────────────────────
# H5 : corps de requête limité à 100 ko (appliqué aussi par core.drf.parsers.CamelCaseJSONParser)
DATA_UPLOAD_MAX_MEMORY_SIZE = 100 * 1024

REST_FRAMEWORK = {
    # H9 : session Django + connexion obligatoire. Les routes publiques déclarent AllowAny
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    # H3/H4 : {"data": ...} + camelCase en sortie ; camelCase -> snake_case en entrée
    "DEFAULT_RENDERER_CLASSES": ["core.drf.renderers.EnvelopeJSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["core.drf.parsers.CamelCaseJSONParser"],
    # H2 : toutes les erreurs au format {"error": {"code", "message"}}
    "EXCEPTION_HANDLER": "core.drf.exceptions.api_exception_handler",
    # H11 : listes COMPLÈTES, sans pagination (le frontend consomme des tableaux)
    "DEFAULT_PAGINATION_CLASS": None,
    # Montants en nombres JSON (le frontend type grossPrice: number), pas en chaînes
    "COERCE_DECIMAL_TO_STRING": False,
    "TEST_REQUEST_DEFAULT_FORMAT": "json",
    # L3 : limitation de débit par IP des routes publiques (core.drf.throttling)
    "DEFAULT_THROTTLE_RATES": {
        "public_quote_submit": "5/hour",
        "public_scoring": "60/minute",
        "public_read": "120/minute",
        "portal_login": "20/hour",  # connexions à l'espace client (e-mail + mot de passe)
        "portal_otp": "30/hour",  # vérification / renvoi du code e-mail
        "portal_reset": "10/hour",  # mot de passe oublié, réinitialisation, activation
    },
}
