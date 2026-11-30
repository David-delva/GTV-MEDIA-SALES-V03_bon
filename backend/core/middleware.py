# backend/core/middleware.py
"""Middlewares transverses."""

from django.conf import settings
from django.http import HttpResponse
from django.utils.cache import patch_cache_control, patch_vary_headers


class NoStoreAuthMiddleware:
    """``Cache-Control: no-store`` sur ``/api/auth/*`` (tâche H7) : ni la session, ni le jeton
    CSRF, ni l'identité de l'utilisateur ne doivent être mis en cache (navigateur, proxy)."""

    prefix = "/api/auth/"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith(self.prefix):
            patch_cache_control(response, no_store=True)
        return response


class CorsMiddleware:
    """CORS minimal, sans dépendance (django-cors-headers n'est pas installé).

    Sert au DÉVELOPPEMENT : le frontend Vite (http://localhost:5173) appelle Django
    (http://localhost:8000) directement, avec cookies de session. Actif seulement pour les
    origines listées dans ``CORS_ALLOWED_ORIGINS`` (correspondance exacte, jamais ``*``
    puisque les requêtes sont authentifiées). Liste vide (production, même domaine) : inactif.
    À placer EN PREMIER dans MIDDLEWARE pour que le préflight ne passe pas par le CSRF.
    """

    allow_methods = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
    allow_headers = "Content-Type, X-CSRFToken"
    max_age = "600"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        allowed_origins = settings.CORS_ALLOWED_ORIGINS
        origin = request.headers.get("Origin")
        allowed = bool(origin) and origin in allowed_origins
        preflight = (
            allowed
            and request.method == "OPTIONS"
            and "Access-Control-Request-Method" in request.headers
        )

        response = HttpResponse(status=204) if preflight else self.get_response(request)

        if allowed_origins:
            patch_vary_headers(response, ("Origin",))
        if allowed:
            response["Access-Control-Allow-Origin"] = origin
            response["Access-Control-Allow-Credentials"] = "true"
            if preflight:
                response["Access-Control-Allow-Methods"] = self.allow_methods
                response["Access-Control-Allow-Headers"] = self.allow_headers
                response["Access-Control-Max-Age"] = self.max_age
        return response
