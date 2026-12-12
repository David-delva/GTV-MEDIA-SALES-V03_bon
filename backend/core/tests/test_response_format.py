# backend/core/tests/test_response_format.py
"""Format de réponse de l'API sur les VRAIS endpoints (tâche N10).

Le frontend attend (partie H) :
    succès  → ``{"data": …}``, clés en camelCase
    erreur  → ``{"error": {"code", "message"}}`` et rien d'autre
    204     → corps vide
``core/tests/test_api_foundation.py`` vérifie ces mécanismes sur des vues de test ; ici on
vérifie qu'ils tiennent sur les routes réelles, avec de vraies données.
"""

import re
import uuid

import pytest

from accounts.models import Role
from core.tests.factories import (
    client_for,
    create_client,
    create_project,
    create_user,
    setup_catalog,
)

pytestmark = pytest.mark.django_db

SNAKE_KEY = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+)+$")  # ex. format_id, gross_price
SOME_UUID = str(uuid.UUID(int=1))


@pytest.fixture
def ctx():
    admin = create_user(Role.ADMIN)
    data = setup_catalog(admin)
    data["admin"] = admin
    data["commercial"] = create_user(Role.COMMERCIAL)
    data["viewer"] = create_user(Role.DG)
    data["client"] = create_client("ACME", sector="BANQUE")
    data["project"] = create_project(data["commercial"], data["card"], client=data["client"])
    return data


def snake_keys(value, path="$") -> list[str]:
    """Chemins des clés JSON restées en snake_case (il ne doit y en avoir aucune)."""
    found = []
    if isinstance(value, dict):
        for key, item in value.items():
            if SNAKE_KEY.match(str(key)):
                found.append(f"{path}.{key}")
            found += snake_keys(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found += snake_keys(item, f"{path}[{index}]")
    return found


# ── succès : enveloppe {"data": …} et camelCase ──────────────────────────────
SUCCESS_ROUTES = [
    ("admin", "/api/auth/me"),
    ("admin", "/api/formats"),
    ("admin", "/api/rate-cards/active"),
    ("admin", "/api/admin/rate-cards"),
    ("admin", "/api/clients"),
    ("admin", "/api/admin/clients"),
    ("admin", "/api/admin/users"),
    ("admin", "/api/admin/dashboard"),
    ("commercial", "/api/projects"),
    ("commercial", "/api/visitor/quote-requests"),
    (None, "/api/public/catalog"),
]


@pytest.mark.parametrize(("who", "url"), SUCCESS_ROUTES, ids=[u for _, u in SUCCESS_ROUTES])
def test_succes_enveloppe_data_et_cles_en_camelcase(ctx, who, url):
    response = client_for(ctx[who] if who else None).get(url)
    assert response.status_code == 200, response.content
    assert response["Content-Type"].startswith("application/json")
    body = response.json()
    assert set(body) == {"data"}
    assert snake_keys(body) == []


def test_le_detail_d_un_projet_est_enveloppe_et_camelcase(ctx):
    response = client_for(ctx["commercial"]).get(f"/api/projects/{ctx['project'].id}")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"data"} and snake_keys(body) == []
    assert {"id", "reference", "title", "status", "createdAt"} <= set(body["data"])


def test_les_listes_sont_des_tableaux_complets_sans_pagination(ctx):
    body = client_for(ctx["admin"]).get("/api/formats").json()
    assert isinstance(body["data"], list) and len(body["data"]) >= 2
    assert not {"count", "next", "previous", "results"} & set(body)


def test_les_montants_sont_des_nombres_json_pas_des_chaines(ctx):
    data = client_for(ctx["admin"]).get("/api/rate-cards/active").json()["data"]
    blob = str(data)
    assert "'grossPrice': '" not in blob  # pas de "500000.00" entre guillemets
    line = data["lines"][0]
    assert isinstance(line["grossPrice"], (int, float)) and line["grossPrice"] > 0
    assert isinstance(line["discountMaxPct"], (int, float))


def test_204_a_un_corps_vide(ctx):
    client = client_for(ctx["admin"])
    response = client.post("/api/auth/logout", {})
    assert response.status_code == 204
    assert response.content == b""


def test_health_n_est_pas_enveloppe(ctx):
    body = client_for().get("/api/health").json()
    assert "data" not in body and body["status"] == "ok"
    assert snake_keys(body) == []


# ── entrée : camelCase accepté, réponse en camelCase ─────────────────────────
def test_creation_avec_une_entree_camelcase_et_sortie_camelcase(ctx):
    response = client_for(ctx["commercial"]).post(
        "/api/projects",
        {
            "title": "Campagne Noël",
            "clientId": str(ctx["client"].id),
            "campaignStart": "2026-12-01",
            "campaignEnd": "2026-12-31",
            "budgetTarget": 5000000,
        },
    )
    assert response.status_code == 201, response.content
    body = response.json()
    assert set(body) == {"data"} and snake_keys(body) == []
    assert set(body["data"]) == {"id"}  # la création ne renvoie que l'identifiant
    detail = client_for(ctx["commercial"]).get(f"/api/projects/{body['data']['id']}").json()
    assert snake_keys(detail) == []
    assert detail["data"]["campaignStart"] == "2026-12-01"  # entrée camelCase bien lue
    assert detail["data"]["budgetTarget"] in (5000000, 5000000.0)


# ── erreurs : {"error": {"code", "message"}} et rien d'autre ─────────────────
ERROR_CASES = [
    # (id, qui, méthode, url, corps, statut, code)
    ("non-connecte", None, "get", "/api/auth/me", None, 401, "UNAUTHENTICATED"),
    ("role-insuffisant", "viewer", "get", "/api/admin/users", None, 403, "FORBIDDEN"),
    ("introuvable", "admin", "get", f"/api/projects/{SOME_UUID}", None, 404, "NOT_FOUND"),
    ("route-inconnue", "admin", "get", "/api/cette-route-n-existe-pas", None, 404, "NOT_FOUND"),
    ("validation", "commercial", "post", "/api/projects", {}, 400, "VALIDATION_ERROR"),
    ("id-non-uuid", "admin", "get", "/api/projects/pas-un-uuid", None, 404, "NOT_FOUND"),
    ("identifiants", None, "post", "/api/auth/login", {"email": "x@gtv.ga", "password": "mauvais"}, 401, "INVALID_CREDENTIALS"),
]  # fmt: skip


@pytest.mark.parametrize(
    ("who", "method", "url", "payload", "status", "code"),
    [case[1:] for case in ERROR_CASES],
    ids=[case[0] for case in ERROR_CASES],
)
def test_erreur_au_format_error_code_message(ctx, who, method, url, payload, status, code):
    client = client_for(ctx[who] if who else None)
    response = (
        getattr(client, method)(url, payload)
        if payload is not None
        else getattr(client, method)(url)
    )
    assert response.status_code == status, response.content
    assert response["Content-Type"].startswith("application/json")
    body = response.json()
    assert set(body) == {"error"}
    # ``details`` (erreurs par champ) n'existe que pour VALIDATION_ERROR
    expected_keys = (
        {"code", "message", "details"} if code == "VALIDATION_ERROR" else {"code", "message"}
    )
    assert set(body["error"]) == expected_keys
    assert body["error"]["code"] == code
    assert isinstance(body["error"]["message"], str) and body["error"]["message"]


def test_methode_non_autorisee_au_meme_format(ctx):
    response = client_for(ctx["admin"]).delete("/api/formats")
    assert response.status_code == 405
    assert set(response.json()) == {"error"}
    assert set(response.json()["error"]) == {"code", "message"}


def test_les_erreurs_ne_fuient_ni_trace_ni_detail_interne(ctx):
    for url in ("/api/projects/pas-un-uuid", "/api/cette-route-n-existe-pas"):
        text = client_for(ctx["admin"]).get(url).content.decode()
        for forbidden in ("Traceback", "django.", 'File "', "psycopg", "SELECT "):
            assert forbidden not in text, f"{url} : « {forbidden} » dans la réponse"


def test_une_erreur_de_validation_ne_renvoie_pas_de_cle_snake_case(ctx):
    body = client_for(ctx["commercial"]).post("/api/projects", {"title": "x"}).json()
    assert snake_keys(body) == []
