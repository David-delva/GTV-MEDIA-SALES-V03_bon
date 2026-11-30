from gtvmediasales.env import get_bool

from .base import *  # noqa: F403

DEBUG = get_bool("DEBUG", True)

# Syntaxe MAILERS de Django 6.1 (reprise du settings généré) — à valider avec `manage.py check`
MAILERS = {
    "default": {"BACKEND": "django.core.mail.backends.console.EmailBackend"},
}
