# backend/accounts/views.py
"""Authentification par formulaire + session Django (partie I). Aucun JWT.

    GET  /api/auth/csrf     pose le cookie ``csrftoken``                      -> 204
    POST /api/auth/login    { email, password } -> { data: { user } }        (cookie ``sessionid``)
    POST /api/auth/logout   détruit la session                                -> 204
    GET  /api/auth/me       { data: { user } } ou 401 UNAUTHENTICATED
    POST /api/auth/password { currentPassword, newPassword } -> 204 (la session reste ouverte)

Tout POST doit envoyer l'en-tête ``X-CSRFToken`` (valeur du cookie ``csrftoken``).
Remplace ``authService.ts`` et ``auth.routes.ts``.
"""

import math
import secrets
from functools import lru_cache
from typing import Any

from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.hashers import check_password, make_password
from django.middleware.csrf import get_token
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.audit import write_audit
from core.errors import AppError
from core.utils import get_client_ip

from .authentication import CsrfEnforcedSessionAuthentication
from .models import User, normalize_email
from .serializers import AuthUserSerializer, PasswordChangeSerializer
from .throttling import LoginLimiter

limiter = LoginLimiter()

AUTH_BACKEND = "django.contrib.auth.backends.ModelBackend"


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    """Hash factice (même hasher que les vrais comptes) comparé quand l'email n'existe pas,
    pour que le temps de réponse ne révèle pas l'existence d'un compte (énumération)."""
    return make_password(secrets.token_hex(16))


def parse_login_body(data: Any) -> tuple[str, str]:
    body = data if isinstance(data, dict) else {}
    email, password = body.get("email"), body.get("password")
    if not isinstance(email, str) or not isinstance(password, str):
        raise AppError(400, "VALIDATION_ERROR", "Email et mot de passe requis")
    clean_email = normalize_email(email)
    if not 3 <= len(clean_email) <= 150 or "@" not in clean_email:
        raise AppError(400, "VALIDATION_ERROR", "Adresse email invalide")
    # On plafonne pour ne pas hacher (Argon2) des entrées énormes.
    if not 1 <= len(password) <= 128:
        raise AppError(400, "VALIDATION_ERROR", "Mot de passe invalide")
    return clean_email, password


class CsrfView(APIView):
    """Pose le cookie ``csrftoken`` ; le frontend l'appelle au démarrage."""

    authentication_classes: list = []
    permission_classes = [AllowAny]

    def get(self, request):
        get_token(request)  # force l'émission du cookie CSRF
        return Response(status=204)


class LoginView(APIView):
    authentication_classes = [CsrfEnforcedSessionAuthentication]
    permission_classes = [AllowAny]

    def post(self, request):
        email, password = parse_login_body(request.data)
        ip = get_client_ip(request)

        wait = limiter.retry_after(ip, email)
        if wait > 0:
            raise AppError(
                429,
                "TOO_MANY_ATTEMPTS",
                f"Trop de tentatives. Réessayez dans {math.ceil(wait / 60)} minute(s).",
                headers={"Retry-After": str(wait)},
            )

        # On n'utilise pas ``authenticate()`` : il refuse les comptes inactifs, or l'état du
        # compte ne doit être révélé qu'APRÈS un mot de passe correct (403 ACCOUNT_DISABLED).
        user = User.objects.filter(email=email).first()
        if user is None:
            check_password(password, _dummy_hash())
            password_ok = False
        else:
            password_ok = user.check_password(password)

        if user is None or not password_ok:
            if user is not None:
                write_audit(
                    "LOGIN_FAILED", entity="user", user=user, entity_id=user.id, request=request
                )
            limiter.record_failure(ip, email)
            # Même réponse que l'email soit inconnu ou le mot de passe faux.
            raise AppError(401, "INVALID_CREDENTIALS", "Identifiants incorrects")

        if not user.is_active:
            write_audit(
                "LOGIN_DENIED_INACTIVE",
                entity="user",
                user=user,
                entity_id=user.id,
                request=request,
            )
            raise AppError(
                403, "ACCOUNT_DISABLED", "Ce compte est désactivé. Contactez un administrateur."
            )

        login(request, user, backend=AUTH_BACKEND)  # régénère la clé de session et le jeton CSRF
        limiter.reset_account(ip, email)
        write_audit("LOGIN_SUCCESS", entity="user", user=user, entity_id=user.id, request=request)
        return Response({"user": AuthUserSerializer(user).data})


class LogoutView(APIView):
    """Idempotent : sans session valide (déjà expirée), répond quand même 204."""

    authentication_classes = [CsrfEnforcedSessionAuthentication]
    permission_classes = [AllowAny]

    def post(self, request):
        user = request.user
        if user.is_authenticated:
            write_audit("LOGOUT", entity="user", user=user, entity_id=user.id, request=request)
        logout(request)
        return Response(status=204)


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({"user": AuthUserSerializer(request.user).data})


class PasswordChangeView(APIView):
    """Changement de son propre mot de passe. Les AUTRES sessions du compte sont invalidées
    (comportement natif de Django) ; ``update_session_auth_hash`` garde la session courante."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data, context={"user": request.user})
        serializer.is_valid(raise_exception=True)
        user = request.user
        user.set_password(serializer.validated_data["new_password"])
        user.save(update_fields=["password"])
        update_session_auth_hash(request, user)
        write_audit(
            "PASSWORD_CHANGED", entity="user", user=user, entity_id=user.id, request=request
        )
        return Response(status=204)
