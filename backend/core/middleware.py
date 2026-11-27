# backend/core/middleware.py
"""Middlewares transverses."""

from django.utils.cache import patch_cache_control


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
