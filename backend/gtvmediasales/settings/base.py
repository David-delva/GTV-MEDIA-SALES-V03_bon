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
CORS_ALLOWED_ORIGINS = get_list("CORS_ALLOWED_ORIGINS")  # django-cors-headers non installé : voir plan A7
TRUST_PROXY = get_bool("TRUST_PROXY", False)  # lu par le limiteur de tentatives (IP client)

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
    "api",
]

AUTH_USER_MODEL = "accounts.User"  # modèle à écrire en C1

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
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
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Sessions en base, durée 8 h par défaut (remplace JWT_EXPIRES_IN)
SESSION_ENGINE = "django.contrib.sessions.backends.db"
SESSION_COOKIE_AGE = get_int("SESSION_COOKIE_AGE_HOURS", 8) * 3600
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"

LANGUAGE_CODE = "fr"
TIME_ZONE = "Africa/Libreville"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
