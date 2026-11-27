# backend/core/tests/test_api_foundation.py
"""Tests du socle API (partie H). Lancer : ``pytest core``."""

from decimal import Decimal
from unittest import mock

import pytest
from django.db import OperationalError
from django.urls import path
from rest_framework import serializers
from rest_framework.exceptions import Throttled
from rest_framework.response import Response
from rest_framework.test import APIClient
from rest_framework.views import APIView

from accounts.models import Role, User
from core.drf.camelcase import camelize, underscoreize
from core.drf.permissions import HasRole
from core.errors import AppError

pytestmark = pytest.mark.django_db


# ── Vues de test (montées uniquement via la fixture ``test_urls``) ───────────
class Echo(APIView):
    authentication_classes: list = []
    permission_classes: list = []

    def post(self, request):
        return Response({"received_keys": sorted(request.data), "duration_sec": 5, "PRIME": 1})


class Protected(APIView):
    def get(self, request):
        return Response({"ok": True})

    def post(self, request):
        return Response({"ok": True})


class AdminOnly(APIView):
    permission_classes = [HasRole("ADMIN")]

    def get(self, request):
        return Response({"ok": True})


class Payload(serializers.Serializer):
    valid_from = serializers.DateField()
    price = serializers.DecimalField(max_digits=10, decimal_places=2)


class Validate(APIView):
    authentication_classes: list = []
    permission_classes: list = []

    def post(self, request):
        s = Payload(data=request.data)
        s.is_valid(raise_exception=True)
        return Response({"price": s.validated_data["price"], "raw": Decimal("1500.50")})


class Fail(APIView):
    authentication_classes: list = []
    permission_classes: list = []

    def get(self, request):
        kind = request.query_params.get("kind")
        if kind == "app":
            raise AppError(418, "TEAPOT", "Je suis une théière", headers={"X-Test": "1"})
        if kind == "throttle":
            raise Throttled(wait=29.2)
        if kind == "boom":
            raise RuntimeError("secret interne")
        if kind == "degraded":
            return Response({"partial": True}, status=206)
        if kind == "empty":
            return Response(status=204)
        return Response(None)


urlpatterns = [
    path("api/t/echo", Echo.as_view()),
    path("api/t/protected", Protected.as_view()),
    path("api/t/admin", AdminOnly.as_view()),
    path("api/t/validate", Validate.as_view()),
    path("api/t/fail", Fail.as_view()),
]


@pytest.fixture
def test_urls(settings):
    settings.ROOT_URLCONF = __name__


def make_user(role: str, email: str = "u@example.com") -> User:
    return User.objects.create_user(
        email=email, password="Str0ng-Passw0rd!", name="Test", role=role
    )


# ── H4 : conversion de casse ─────────────────────────────────────────────────
def test_camelcase_roundtrip_and_untouched_keys():
    data = {"format_id": 1, "nested": [{"valid_to": None}], "PRIME": {"day_part": 2}, "2f1c": 3}
    out = camelize(data)
    assert out == {"formatId": 1, "nested": [{"validTo": None}], "PRIME": {"dayPart": 2}, "2f1c": 3}
    assert underscoreize(out) == data


# ── H8 ───────────────────────────────────────────────────────────────────────
def test_health_ok_sans_enveloppe():
    r = APIClient().get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "database": "up"}


def test_health_503_si_base_injoignable():
    with mock.patch("core.views.connection.cursor", side_effect=OperationalError("down")):
        r = APIClient().get("/api/health")
    assert r.status_code == 503
    assert r.json() == {"status": "degraded", "database": "down"}


# ── H6 / H7 ──────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("method", ["get", "post", "delete"])
def test_route_inconnue_404_json(method):
    r = getattr(APIClient(), method)("/api/nimporte/quoi", {}, format="json")
    assert r.status_code == 404
    assert r.json() == {"error": {"code": "NOT_FOUND", "message": "Ressource introuvable"}}


def test_no_store_sur_api_auth():
    assert "no-store" in APIClient().get("/api/auth/me")["Cache-Control"]
    assert "no-store" not in (APIClient().get("/api/health").get("Cache-Control") or "")


# ── H3 / H4 / H5 ─────────────────────────────────────────────────────────────
def test_enveloppe_camelcase_en_sortie_et_snake_case_en_entree(test_urls):
    r = APIClient().post("/api/t/echo", {"formatId": "x", "targetSegment": "y"}, format="json")
    assert r.status_code == 200
    expected = {"receivedKeys": ["format_id", "target_segment"], "durationSec": 5, "PRIME": 1}
    assert r.json() == {"data": expected}


def test_json_invalide(test_urls):
    r = APIClient().post("/api/t/echo", "{pas du json", content_type="application/json")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "INVALID_JSON"


def test_corps_trop_gros(test_urls):
    body = '{"a": "' + "x" * (100 * 1024) + '"}'
    r = APIClient().post("/api/t/echo", body, content_type="application/json")
    assert r.status_code == 413
    assert r.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"


def test_montants_decimaux_en_nombres(test_urls):
    payload = {"validFrom": "2026-01-01", "price": "1500.50"}
    r = APIClient().post("/api/t/validate", payload, format="json")
    assert r.status_code == 200
    assert r.json() == {"data": {"price": 1500.5, "raw": 1500.5}}


def test_statuts_particuliers(test_urls):
    c = APIClient()
    assert c.get("/api/t/fail?kind=degraded").status_code == 206
    assert c.get("/api/t/fail?kind=degraded").json() == {"data": {"partial": True}}
    r = c.get("/api/t/fail?kind=empty")
    assert r.status_code == 204 and r.content == b""
    assert c.get("/api/t/fail").json() == {"data": None}


# ── H2 : erreurs ─────────────────────────────────────────────────────────────
def test_validation_error(test_urls):
    r = APIClient().post("/api/t/validate", {"price": "abc"}, format="json")
    assert r.status_code == 400
    err = r.json()["error"]
    assert err["code"] == "VALIDATION_ERROR"
    assert set(err["details"]) == {"validFrom", "price"}
    assert "validFrom" in err["message"] or "price" in err["message"]


def test_app_error_avec_en_tetes(test_urls):
    r = APIClient().get("/api/t/fail?kind=app")
    assert r.status_code == 418 and r["X-Test"] == "1"
    assert r.json() == {"error": {"code": "TEAPOT", "message": "Je suis une théière"}}


def test_throttled_429_retry_after(test_urls):
    r = APIClient().get("/api/t/fail?kind=throttle")
    assert r.status_code == 429 and r["Retry-After"] == "30"
    assert r.json()["error"]["code"] == "TOO_MANY_ATTEMPTS"


def test_erreur_interne_sans_fuite(test_urls):
    r = APIClient().get("/api/t/fail?kind=boom")
    assert r.status_code == 500
    assert r.json() == {"error": {"code": "INTERNAL_ERROR", "message": "Erreur interne du serveur"}}
    assert "secret" not in r.content.decode()


def test_methode_non_autorisee(test_urls):
    r = APIClient().delete("/api/t/echo")
    assert r.status_code == 405
    assert r.json()["error"]["code"] == "METHOD_NOT_ALLOWED"


# ── H9 / H10 : authentification et rôles ─────────────────────────────────────
def test_non_connecte_401(test_urls):
    r = APIClient().get("/api/t/protected")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "UNAUTHENTICATED"


def test_roles(test_urls):
    viewer = make_user(Role.VIEWER, "v@example.com")
    admin = make_user(Role.ADMIN, "a@example.com")
    c = APIClient()
    assert c.get("/api/t/admin").status_code == 401
    c.force_authenticate(viewer)
    r = c.get("/api/t/admin")
    assert r.status_code == 403 and r.json()["error"]["code"] == "FORBIDDEN"
    c.force_authenticate(admin)
    assert c.get("/api/t/admin").json() == {"data": {"ok": True}}


def test_role_inconnu_refuse():
    with pytest.raises(ValueError):
        HasRole("SUPERBOSS")


def test_csrf_refuse_en_session(test_urls):
    make_user(Role.COMMERCIAL)
    c = APIClient(enforce_csrf_checks=True)
    assert c.login(email="u@example.com", password="Str0ng-Passw0rd!")
    assert c.get("/api/t/protected").status_code == 200  # GET : pas de CSRF
    r = c.post("/api/t/protected", {}, format="json")
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "CSRF_FAILED"
