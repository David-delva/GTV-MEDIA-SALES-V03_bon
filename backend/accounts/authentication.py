# backend/accounts/authentication.py
"""Authentification par session Django pour les endpoints de connexion / déconnexion."""

from rest_framework.authentication import SessionAuthentication


class CsrfEnforcedSessionAuthentication(SessionAuthentication):
    """``SessionAuthentication`` qui exige le jeton CSRF MÊME pour un visiteur anonyme.

    DRF n'applique le CSRF qu'aux requêtes déjà authentifiées par session : sans cette classe,
    ``POST /api/auth/login`` (anonyme) serait ouvert au « login CSRF » (un site tiers
    connecterait la victime au compte de l'attaquant). Les méthodes sûres (GET...) passent.
    Un jeton manquant -> ``PermissionDenied("CSRF Failed...")`` -> 403 ``CSRF_FAILED``.
    """

    def authenticate(self, request):
        result = super().authenticate(request)
        if result is None:
            self.enforce_csrf(request)
        return result
