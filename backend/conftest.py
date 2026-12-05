# backend/conftest.py
"""Fixtures pytest communes (tâche N1).

Base de test : PostgreSQL (``--reuse-db`` dans ``pytest.ini`` ; ``--create-db`` pour la recréer).
Les contraintes ``CHECK`` / ``UniqueConstraint(condition=…)`` et ``DISTINCT ON`` n'existent que
sur PostgreSQL : aucun test ne doit tourner sur SQLite.

Utilisateurs par rôle (ADMIN / COMMERCIAL / VIEWER)
    ``user_admin``, ``user_commercial``, ``user_viewer``

Clients API
    ``api_anonymous``                          sans session
    ``api_admin`` / ``api_commercial`` / ``api_viewer``
                                               session ouverte directement (``force_login``) :
                                               le CSRF n'est PAS exigé, comme dans un test DRF classique
    ``api_csrf``                               client qui applique le CSRF comme un navigateur ;
                                               ``.csrf_headers()`` donne l'en-tête ``X-CSRFToken`` et
                                               ``.login_as(user)`` passe par ``POST /api/auth/login``
    ``api_as``                                 fabrique : ``api_as(user)`` → client avec session

Les noms évitent ``admin_user`` / ``admin_client`` / ``client`` (déjà fournis par pytest-django).
Les fabriques de données métier (formats, grilles, projets…) restent dans ``core/tests/factories.py``.
"""

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from accounts.models import Role, User
from core.tests.factories import PASSWORD, client_for, create_user


@pytest.fixture(autouse=True)
def _clear_cache():
    """Le limiteur de connexion stocke ses compteurs dans le cache : repartir de zéro."""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def _synchronous_email(settings):
    """Pas de fil d'exécution en test : l'e-mail est expédié dès le commit."""
    settings.EMAIL_ASYNC = False


# ── utilisateurs par rôle ────────────────────────────────────────────────────
@pytest.fixture
def user_admin(db) -> User:
    return create_user(Role.ADMIN)


@pytest.fixture
def user_commercial(db) -> User:
    return create_user(Role.COMMERCIAL)


@pytest.fixture
def user_viewer(db) -> User:
    return create_user(Role.VIEWER)


# ── clients API ──────────────────────────────────────────────────────────────
@pytest.fixture
def api_anonymous() -> APIClient:
    return client_for()


@pytest.fixture
def api_as():
    """Fabrique : ``api_as(user)`` retourne un client dont la session est ouverte pour ``user``."""
    return client_for


@pytest.fixture
def api_admin(user_admin) -> APIClient:
    return client_for(user_admin)


@pytest.fixture
def api_commercial(user_commercial) -> APIClient:
    return client_for(user_commercial)


@pytest.fixture
def api_viewer(user_viewer) -> APIClient:
    return client_for(user_viewer)


class CsrfApiClient(APIClient):
    """Client de test qui applique le CSRF (comme un navigateur) et sait se connecter pour de vrai."""

    def __init__(self, **kwargs):
        super().__init__(enforce_csrf_checks=True, **kwargs)

    def csrf_headers(self) -> dict:
        """En-tête ``X-CSRFToken`` ; pose d'abord le cookie via ``GET /api/auth/csrf`` si besoin."""
        if "csrftoken" not in self.cookies:
            assert self.get("/api/auth/csrf").status_code == 204
        return {"HTTP_X_CSRFTOKEN": self.cookies["csrftoken"].value}

    def login_as(self, user: User, password: str = PASSWORD):
        """Connexion par le vrai endpoint (session + cookie), avec le jeton CSRF."""
        response = self.post(
            "/api/auth/login",
            {"email": user.email, "password": password},
            **self.csrf_headers(),
        )
        assert response.status_code == 200, response.content
        return response


@pytest.fixture
def api_csrf() -> CsrfApiClient:
    return CsrfApiClient()
