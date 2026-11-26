"""Lecture de l'environnement (.env + variables système) — tâches B4/B5."""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
ROOT_DIR = BASE_DIR.parent  # racine du projet : .env partagés avec le frontend (Vite)

# Mode aligné sur Vite : "production" pour settings.prod (wsgi/asgi), sinon "development".
ENV_MODE = (
    "production"
    if os.environ.get("DJANGO_SETTINGS_MODULE", "").endswith(".prod")
    else "development"
)

# Priorité : variables système > .env.<mode> > .env (load_dotenv n'écrase jamais l'existant,
# le fichier de mode est donc chargé en premier).
load_dotenv(ROOT_DIR / f".env.{ENV_MODE}")
load_dotenv(ROOT_DIR / ".env")

SECRET_KEY_MIN_LENGTH = 32
_TRUE = {"1", "true", "yes", "on"}


def get_str(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def get_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    return default if value is None else value.strip().lower() in _TRUE


def get_int(name: str, default: int) -> int:
    value = os.environ.get(name, "").strip()
    if not value:
        return default
    try:
        return int(value)
    except ValueError as exc:
        raise ImproperlyConfigured(f"{name} doit être un entier.") from exc


def get_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


def get_secret_key() -> str:
    """Refuse de démarrer sans clé secrète d'au moins 32 caractères."""
    key = get_str("DJANGO_SECRET_KEY")
    if len(key) < SECRET_KEY_MIN_LENGTH:
        raise ImproperlyConfigured(
            f"DJANGO_SECRET_KEY est absent ou trop court (minimum {SECRET_KEY_MIN_LENGTH} caractères). "
            "Générer : python -c \"import secrets; print(secrets.token_urlsafe(64))\""
        )
    return key
