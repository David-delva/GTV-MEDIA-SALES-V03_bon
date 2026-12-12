# backend/core/drf/throttling.py
"""Limitation de débit par IP des routes publiques (tâche L3).

Utilise la MÊME notion d'IP que le limiteur de connexion (``core.utils.get_client_ip``) :
``X-Forwarded-For`` n'est lu que si ``TRUST_PROXY=true``, et seule sa dernière adresse compte
(le défaut de DRF prend la première, falsifiable par le client).

Les débits se règlent dans ``REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]``. Dépassement ->
``Throttled`` -> 429 ``TOO_MANY_ATTEMPTS`` + ``Retry-After`` (voir ``exceptions.py``).
"""

from rest_framework.throttling import SimpleRateThrottle

from core.utils import get_client_ip


class ClientIPThrottle(SimpleRateThrottle):
    def get_cache_key(self, request, view):
        ip = get_client_ip(request) or "unknown"
        return self.cache_format % {"scope": self.scope, "ident": ip}


class PublicQuoteSubmitThrottle(ClientIPThrottle):
    scope = "public_quote_submit"


class PublicScoringThrottle(ClientIPThrottle):
    scope = "public_scoring"


class PublicReadThrottle(ClientIPThrottle):
    scope = "public_read"


class PortalLoginThrottle(ClientIPThrottle):
    scope = "portal_login"


class PortalOtpThrottle(ClientIPThrottle):
    """Vérification et renvoi du code de connexion reçu par e-mail."""

    scope = "portal_otp"


class PortalResetThrottle(ClientIPThrottle):
    """Mot de passe oublié, réinitialisation et activation d'un compte."""

    scope = "portal_reset"
