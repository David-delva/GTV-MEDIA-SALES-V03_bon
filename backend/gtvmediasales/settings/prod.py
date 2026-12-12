# backend/gtvmediasales/settings/prod.py
"""Production : Gunicorn derrière un reverse proxy (nginx...) qui sert le frontend ET ``/api``
sur le MÊME domaine (cookies de session et CSRF simples, pas de CORS). Voir deploy/nginx.conf."""

import os

from django.core.exceptions import ImproperlyConfigured

from gtvmediasales.env import get_bool, get_int, get_str

from .base import *  # noqa: F403

DEBUG = False

# ALLOWED_HOSTS doit être fourni explicitement (pas de valeur localhost implicite en production).
if not os.environ.get("ALLOWED_HOSTS", "").strip() or ALLOWED_HOSTS == ["localhost", "127.0.0.1"]:  # noqa: F405
    raise ImproperlyConfigured("ALLOWED_HOSTS doit être défini en production (ex. ventes.gtv.ga).")
if not CSRF_TRUSTED_ORIGINS:  # noqa: F405
    raise ImproperlyConfigured(
        "CSRF_TRUSTED_ORIGINS doit être défini en production (ex. https://ventes.gtv.ga)."
    )

# Cookies et HTTPS
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_SSL_REDIRECT = get_bool("SECURE_SSL_REDIRECT", True)
SECURE_REDIRECT_EXEMPT = [
    r"^api/health$"
]  # sondes de santé du reverse proxy / Docker (HTTP interne)
SECURE_HSTS_SECONDS = get_int("SECURE_HSTS_SECONDS", 31536000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = get_bool("SECURE_HSTS_PRELOAD", False)
if not SECURE_HSTS_PRELOAD:
    # Préchargement HSTS : inscription volontaire et difficile à annuler (tous les sous-domaines).
    # Désactivé par défaut ; l'avertissement de « check --deploy » est donc attendu.
    SILENCED_SYSTEM_CHECKS = ["security.W021"]
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
if TRUST_PROXY:  # noqa: F405
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Transport e-mail : SMTP réel, configuré par EMAIL_HOST, EMAIL_PORT, EMAIL_HOST_USER, EMAIL_HOST_PASSWORD...
if not get_str("EMAIL_HOST"):
    raise ImproperlyConfigured(
        "EMAIL_HOST doit être défini en production (envoi des e-mails clients)."
    )
MAILERS = smtp_mailers()  # noqa: F405

# Cache en base, partagé entre les workers Gunicorn (limiteur de connexion, Q6).
# Table à créer UNE fois : python manage.py createcachetable
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "django_cache",
    }
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": os.environ.get("LOG_LEVEL", "INFO")},
}
