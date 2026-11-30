# backend/core/tests/test_cors.py
"""CORS de développement : le frontend Vite (:5173) appelle Django (:8000) directement."""

import pytest
from django.http import HttpResponse

from core.middleware import CorsMiddleware

ORIGIN = "http://localhost:5173"


def _middleware(settings, origins):
    settings.CORS_ALLOWED_ORIGINS = origins
    calls = []

    def get_response(request):
        calls.append(request)
        return HttpResponse("ok")

    return CorsMiddleware(get_response), calls


def test_origine_autorisee_recoit_les_en_tetes_avec_cookies(rf, settings):
    middleware, _ = _middleware(settings, [ORIGIN])
    response = middleware(rf.get("/api/health", HTTP_ORIGIN=ORIGIN))
    assert response["Access-Control-Allow-Origin"] == ORIGIN
    assert response["Access-Control-Allow-Credentials"] == "true"
    assert "Origin" in response["Vary"]


def test_origine_inconnue_ne_recoit_aucun_en_tete_cors(rf, settings):
    middleware, _ = _middleware(settings, [ORIGIN])
    response = middleware(rf.get("/api/health", HTTP_ORIGIN="http://evil.example"))
    assert "Access-Control-Allow-Origin" not in response
    assert "Access-Control-Allow-Credentials" not in response


def test_preflight_repond_204_sans_atteindre_la_vue(rf, settings):
    middleware, calls = _middleware(settings, [ORIGIN])
    request = rf.options(
        "/api/auth/login",
        HTTP_ORIGIN=ORIGIN,
        HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
        HTTP_ACCESS_CONTROL_REQUEST_HEADERS="content-type,x-csrftoken",
    )
    response = middleware(request)
    assert response.status_code == 204
    assert calls == []
    assert "POST" in response["Access-Control-Allow-Methods"]
    assert "X-CSRFToken" in response["Access-Control-Allow-Headers"]
    assert response["Access-Control-Allow-Credentials"] == "true"


def test_preflight_origine_inconnue_n_est_pas_valide(rf, settings):
    middleware, calls = _middleware(settings, [ORIGIN])
    request = rf.options(
        "/api/auth/login",
        HTTP_ORIGIN="http://evil.example",
        HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
    )
    response = middleware(request)
    assert "Access-Control-Allow-Origin" not in response
    assert len(calls) == 1  # traité comme une requête ordinaire, sans autorisation CORS


@pytest.mark.parametrize("origins", [[]])
def test_liste_vide_production_aucun_effet(rf, settings, origins):
    middleware, _ = _middleware(settings, origins)
    response = middleware(rf.get("/api/health", HTTP_ORIGIN=ORIGIN))
    assert "Access-Control-Allow-Origin" not in response
    assert "Vary" not in response
