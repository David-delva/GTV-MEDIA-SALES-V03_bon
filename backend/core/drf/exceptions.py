# backend/core/drf/exceptions.py
"""Gestionnaire d'exceptions DRF (tâche H2) : TOUTE erreur de l'API sort en

    { "error": { "code": "...", "message": "..." } }          (+ "details" pour VALIDATION_ERROR)

Codes : VALIDATION_ERROR 400 · INVALID_JSON 400 · UNAUTHENTICATED 401 · FORBIDDEN 403 ·
CSRF_FAILED 403 · NOT_FOUND 404 · TOO_MANY_ATTEMPTS 429 · INTERNAL_ERROR 500, plus
PAYLOAD_TOO_LARGE 413, METHOD_NOT_ALLOWED 405, NOT_ACCEPTABLE 406, UNSUPPORTED_MEDIA_TYPE 415.

Piège DRF : avec ``SessionAuthentication`` (pas d'en-tête WWW-Authenticate), DRF transforme
lui-même ``NotAuthenticated`` en 403 AVANT d'appeler ce gestionnaire. On se base donc sur la
CLASSE de l'exception, jamais sur ``exc.status_code``, pour renvoyer bien 401.
"""

import logging
import math
from typing import Any

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import RequestDataTooBig
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404
from rest_framework import exceptions as drf
from rest_framework.response import Response
from rest_framework.views import set_rollback

from core.errors import AppError

from .camelcase import to_camel

logger = logging.getLogger("gtvmediasales.api")

CSRF_REASON_PREFIX = "CSRF Failed"  # message levé par SessionAuthentication.enforce_csrf


def _error(
    status: int,
    code: str,
    message: str,
    *,
    headers: dict[str, str] | None = None,
    details: Any = None,
) -> Response:
    body: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        body["details"] = details
    return Response({"error": body}, status=status, headers=headers)


def _plain(detail: Any) -> Any:
    """ErrorDetail -> str (structure dict/list conservée)."""
    if isinstance(detail, dict):
        return {str(k): _plain(v) for k, v in detail.items()}
    if isinstance(detail, (list, tuple)):
        return [_plain(v) for v in detail]
    return str(detail)


def _first_error(detail: Any, path: tuple[str, ...] = ()) -> tuple[tuple[str, ...], str] | None:
    if isinstance(detail, dict):
        for key, value in detail.items():
            found = _first_error(value, (*path, str(key)))
            if found:
                return found
        return None
    if isinstance(detail, (list, tuple)):
        for index, value in enumerate(detail):
            sub_path = path if isinstance(value, str) else (*path, str(index))
            found = _first_error(value, sub_path)
            if found:
                return found
        return None
    return path, str(detail)


def _validation_response(detail: Any) -> Response:
    plain = _plain(detail)
    found = _first_error(plain)
    message = "Données invalides"
    if found:
        path, text = found
        parts = [str(to_camel(p)) for p in path if p != "non_field_errors"]
        message = f"{'.'.join(parts)} : {text}" if parts else text
    return _error(400, "VALIDATION_ERROR", message, details=plain)


def api_exception_handler(exc: Exception, context: dict[str, Any]) -> Response:
    set_rollback()  # comme le gestionnaire DRF par défaut (utile si ATOMIC_REQUESTS)

    if isinstance(exc, AppError):
        return _error(exc.status, exc.code, exc.message, headers=exc.headers)

    if isinstance(exc, RequestDataTooBig):  # DATA_UPLOAD_MAX_MEMORY_SIZE dépassé (request.body)
        return _error(413, "PAYLOAD_TOO_LARGE", "Corps de requête trop volumineux (maximum 100 ko)")

    if isinstance(exc, drf.ParseError):
        return _error(400, "INVALID_JSON", "Corps de requête JSON invalide")

    if isinstance(exc, drf.ValidationError):
        return _validation_response(exc.detail)

    if isinstance(exc, DjangoValidationError):
        detail = exc.message_dict if hasattr(exc, "error_dict") else exc.messages
        return _validation_response(detail)

    if isinstance(exc, (drf.NotAuthenticated, drf.AuthenticationFailed)):
        return _error(401, "UNAUTHENTICATED", "Authentification requise")

    if isinstance(exc, (drf.PermissionDenied, DjangoPermissionDenied)):
        if str(getattr(exc, "detail", "")).startswith(CSRF_REASON_PREFIX):
            return _error(403, "CSRF_FAILED", "Jeton CSRF manquant ou invalide")
        return _error(403, "FORBIDDEN", "Accès refusé")

    if isinstance(exc, (drf.NotFound, Http404)):
        return _error(404, "NOT_FOUND", "Ressource introuvable")

    if isinstance(exc, drf.Throttled):
        headers = {"Retry-After": str(math.ceil(exc.wait))} if exc.wait else None
        message = "Trop de tentatives"
        if exc.wait:
            message += f", réessayez dans {math.ceil(exc.wait)} secondes"
        return _error(429, "TOO_MANY_ATTEMPTS", message, headers=headers)

    if isinstance(exc, drf.MethodNotAllowed):
        return _error(405, "METHOD_NOT_ALLOWED", "Méthode non autorisée")

    if isinstance(exc, drf.NotAcceptable):
        return _error(406, "NOT_ACCEPTABLE", "Format de réponse non acceptable")

    if isinstance(exc, drf.UnsupportedMediaType):
        return _error(
            415, "UNSUPPORTED_MEDIA_TYPE", "Le corps doit être du JSON (application/json)"
        )

    if isinstance(exc, drf.APIException):
        return _error(exc.status_code, str(exc.default_code).upper(), str(exc.detail))

    request = context.get("request")
    logger.error(
        "Erreur non gérée sur %s %s",
        getattr(request, "method", "?"),
        getattr(request, "path", "?"),
        exc_info=exc,
    )
    return _error(500, "INTERNAL_ERROR", "Erreur interne du serveur")
