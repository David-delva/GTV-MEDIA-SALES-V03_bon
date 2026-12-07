"""Authentification de l'espace client (R5) — séparée des comptes GTV.

* Connexion sans mot de passe : lien e-mail à usage unique, valable 15 minutes (jeton aléatoire
  dont seul le hachage SHA-256 est stocké dans ``TrackingToken``, ``subject_type='portal_client'``).
* La session Django porte ``portal_client_id`` + une échéance (4 h) ; elle ne donne AUCUN droit
  sur l'API interne (``request.user`` reste anonyme pour les vues GTV) et les vues ``/portal/*``
  n'acceptent QUE cette authentification : une session GTV n'ouvre pas l'espace client.
* Toutes les données sont filtrées par ``request.user.client`` : un client ne voit jamais les
  pièces d'une autre entreprise (404, comme une ressource inexistante).
* CSRF exigé sur les requêtes non sûres, comme pour la session GTV.
"""

from datetime import datetime, timedelta

from django.middleware.csrf import rotate_token
from django.utils import timezone
from rest_framework.authentication import BaseAuthentication, CSRFCheck
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import SAFE_METHODS, BasePermission

from crm.models import Client

SESSION_CLIENT = "portal_client_id"
SESSION_EXPIRES = "portal_expires_at"
SESSION_PREVIEW = "portal_preview"  # ouverte par un administrateur GTV : consultation seule
SESSION_HOURS = 4
LOGIN_TOKEN_MINUTES = 15
SUBJECT = "portal_client"


class PortalPrincipal:
    """« Utilisateur » d'une requête de l'espace client : l'entreprise connectée."""

    is_authenticated = True
    is_active = True
    is_anonymous = False
    role = None  # aucun rôle GTV : HasRole() refuse toujours

    def __init__(self, client: Client, preview: bool = False):
        self.client = client
        self.preview = preview
        self.pk = None

    def __str__(self) -> str:
        return f"portal:{self.client.name}"


def enforce_csrf(request) -> None:
    check = CSRFCheck(lambda r: None)
    check.process_request(request)
    reason = check.process_view(request, None, (), {})
    if reason:
        raise PermissionDenied(f"CSRF Failed: {reason}")


def open_session(request, client: Client, *, preview: bool = False) -> None:
    session = request.session
    session.cycle_key()  # nouvelle clé de session : pas de fixation
    rotate_token(request)  # nouveau jeton CSRF après connexion, comme django.contrib.auth.login
    session[SESSION_CLIENT] = str(client.id)
    session[SESSION_PREVIEW] = preview
    session[SESSION_EXPIRES] = (timezone.now() + timedelta(hours=SESSION_HOURS)).isoformat()


def close_session(request) -> None:
    for key in (SESSION_CLIENT, SESSION_EXPIRES, SESSION_PREVIEW):
        request.session.pop(key, None)


def session_client(request) -> Client | None:
    session = getattr(request, "session", None)
    if session is None:
        return None
    client_id, expires = session.get(SESSION_CLIENT), session.get(SESSION_EXPIRES)
    if not client_id or not expires:
        return None
    try:
        expired = datetime.fromisoformat(expires) <= timezone.now()
    except (TypeError, ValueError):
        expired = True
    if expired:
        close_session(request)
        return None
    return Client.objects.filter(pk=client_id, is_active=True).first()


class PortalAuthentication(BaseAuthentication):
    def authenticate(self, request):
        client = session_client(request._request)
        if client is None:
            return None
        preview = bool(request._request.session.get(SESSION_PREVIEW))
        if preview and request.method not in SAFE_METHODS:
            raise PermissionDenied("Aperçu administrateur : l'espace client est en consultation seule.")
        enforce_csrf(request._request)
        return PortalPrincipal(client, preview), None


class IsPortalClient(BasePermission):
    message = "Connectez-vous à votre espace client."

    def has_permission(self, request, view):
        return isinstance(request.user, PortalPrincipal)
