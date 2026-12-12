"""Authentification de l'espace client — séparée des comptes GTV.

* Une PERSONNE (``PortalUser``) se connecte : e-mail + mot de passe, puis code e-mail sur un
  appareil inconnu (voir ``portal.accounts``). La session porte la personne, l'entreprise
  ouverte et une ``PortalSession`` révocable.
* Expiration : 30 min d'inactivité, 8 h au maximum. Chaque requête vérifie que la session n'est
  pas révoquée, que la personne est active et toujours rattachée à l'entreprise.
* La session ne donne AUCUN droit sur l'API interne (``request.user`` reste anonyme pour les vues
  GTV) et les vues ``/portal/*`` n'acceptent QUE cette authentification.
* Toutes les données sont filtrées par ``request.user.client`` : un client ne voit jamais les
  pièces d'une autre entreprise (404, comme une ressource inexistante).
* Aperçu administrateur : session « preview » sans personne, en consultation seule.
* CSRF exigé sur les requêtes non sûres, comme pour la session GTV.
"""

from datetime import datetime, timedelta

from django.middleware.csrf import rotate_token
from django.utils import timezone
from rest_framework.authentication import BaseAuthentication, CSRFCheck
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import SAFE_METHODS, BasePermission

from crm.models import Client

from .models import ACTIVE_MEMBERSHIP, PortalMembership, PortalSession, PortalUser

SESSION_ID = "portal_session_id"
SESSION_CLIENT = "portal_client_id"  # aperçu administrateur uniquement
SESSION_EXPIRES = "portal_expires_at"  # aperçu administrateur uniquement
SESSION_PREVIEW = "portal_preview"
SESSION_PENDING = "portal_pending"  # étape de connexion en cours : {user_id, step, at, next}
IDLE_MINUTES = 30
MAX_HOURS = 8
PREVIEW_HOURS = 4
PENDING_MINUTES = 15
TOUCH_SECONDS = 60  # fréquence maximale d'écriture de ``last_seen_at``


class PortalPrincipal:
    """« Utilisateur » d'une requête de l'espace client : la personne et l'entreprise ouverte."""

    is_authenticated = True
    is_active = True
    is_anonymous = False
    role = None  # aucun rôle GTV : HasRole() refuse toujours

    def __init__(
        self,
        client: Client,
        preview: bool = False,
        user: PortalUser | None = None,
        session: PortalSession | None = None,
    ):
        self.client = client
        self.preview = preview
        self.portal_user = user
        self.portal_session = session
        self.pk = None

    def __str__(self) -> str:
        who = self.portal_user.email if self.portal_user else "aperçu"
        return f"portal:{who}@{self.client.name}"


def enforce_csrf(request) -> None:
    check = CSRFCheck(lambda r: None)
    check.process_request(request)
    reason = check.process_view(request, None, (), {})
    if reason:
        raise PermissionDenied(f"CSRF Failed: {reason}")


def _fresh_session(request) -> None:
    request.session.cycle_key()  # nouvelle clé de session : pas de fixation
    rotate_token(request)  # nouveau jeton CSRF après connexion, comme django.contrib.auth.login


def open_session(request, portal_session: PortalSession) -> None:
    close_session(request)
    _fresh_session(request)
    request.session[SESSION_ID] = str(portal_session.id)


def open_preview(request, client: Client) -> None:
    close_session(request)
    _fresh_session(request)
    request.session[SESSION_CLIENT] = str(client.id)
    request.session[SESSION_PREVIEW] = True
    request.session[SESSION_EXPIRES] = (timezone.now() + timedelta(hours=PREVIEW_HOURS)).isoformat()


def close_session(request) -> None:
    for key in (SESSION_ID, SESSION_CLIENT, SESSION_EXPIRES, SESSION_PREVIEW, SESSION_PENDING):
        request.session.pop(key, None)


# ── étape de connexion en cours (entre le mot de passe et le code) ───────────


def set_pending(request, user: PortalUser, step: str, next_url: str = "") -> None:
    request.session[SESSION_PENDING] = {
        "user_id": str(user.id),
        "step": step,
        "at": timezone.now().isoformat(),
        "next": next_url[:300],
    }


def get_pending(request, step: str) -> tuple[PortalUser | None, str]:
    data = request.session.get(SESSION_PENDING) or {}
    try:
        fresh = datetime.fromisoformat(data["at"]) > timezone.now() - timedelta(
            minutes=PENDING_MINUTES
        )
    except KeyError, TypeError, ValueError:
        fresh = False
    if not fresh or data.get("step") != step:
        return None, ""
    user = PortalUser.objects.filter(pk=data.get("user_id"), is_active=True).first()
    return user, data.get("next", "")


def clear_pending(request) -> None:
    request.session.pop(SESSION_PENDING, None)


# ── lecture de la session ────────────────────────────────────────────────────


def _preview_client(request) -> Client | None:
    session = request.session
    client_id, expires = session.get(SESSION_CLIENT), session.get(SESSION_EXPIRES)
    if not client_id or not expires or not session.get(SESSION_PREVIEW):
        return None
    try:
        expired = datetime.fromisoformat(expires) <= timezone.now()
    except TypeError, ValueError:
        expired = True
    if expired:
        close_session(request)
        return None
    return Client.objects.filter(pk=client_id, is_active=True).first()


def session_principal(request) -> PortalPrincipal | None:
    session = getattr(request, "session", None)
    if session is None:
        return None
    if session.get(SESSION_PREVIEW):
        client = _preview_client(request)
        return PortalPrincipal(client, preview=True) if client else None
    session_id = session.get(SESSION_ID)
    if not session_id:
        return None
    row = (
        PortalSession.objects.select_related("user", "client")
        .filter(pk=session_id, revoked_at__isnull=True)
        .first()
    )
    now = timezone.now()
    valid = (
        row is not None
        and row.user.is_active
        and row.client.is_active
        and row.last_seen_at > now - timedelta(minutes=IDLE_MINUTES)
        and row.created_at > now - timedelta(hours=MAX_HOURS)
        and PortalMembership.objects.filter(
            ACTIVE_MEMBERSHIP, user=row.user, client=row.client
        ).exists()
    )
    if not valid:
        if row is not None and row.revoked_at is None:
            row.revoked_at = now
            row.save(update_fields=["revoked_at"])
        close_session(request)
        return None
    if row.last_seen_at < now - timedelta(seconds=TOUCH_SECONDS):
        row.last_seen_at = now
        row.save(update_fields=["last_seen_at"])
    return PortalPrincipal(row.client, user=row.user, session=row)


class PortalAuthentication(BaseAuthentication):
    def authenticate(self, request):
        principal = session_principal(request._request)
        if principal is None:
            return None
        if principal.preview and request.method not in SAFE_METHODS:
            raise PermissionDenied(
                "Aperçu administrateur : l'espace client est en consultation seule."
            )
        enforce_csrf(request._request)
        return principal, None


class IsPortalClient(BasePermission):
    message = "Connectez-vous à votre espace client."

    def has_permission(self, request, view):
        return isinstance(request.user, PortalPrincipal)


class IsPortalMember(IsPortalClient):
    """Une personne connectée (pas l'aperçu administrateur)."""

    message = "Réservé aux personnes connectées à l'espace client."

    def has_permission(self, request, view):
        return super().has_permission(request, view) and request.user.portal_user is not None
