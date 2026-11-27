# backend/accounts/tests/test_auth_session.py
"""Tests de l'authentification par session (partie I) : login, logout, me, CSRF, audit,
révocation des sessions, anti-énumération."""

from unittest import mock

import pytest
from rest_framework.test import APIClient

from accounts.models import Role, User
from core.models import AuditLog

pytestmark = pytest.mark.django_db

PASSWORD = "Str0ng-Passw0rd!"
EMAIL = "commercial@gtv.ga"


def make_user(role=Role.COMMERCIAL, email=EMAIL, **extra) -> User:
    return User.objects.create_user(email=email, password=PASSWORD, name="Jean", role=role, **extra)


def csrf_client() -> APIClient:
    """Client qui applique le CSRF comme un vrai navigateur."""
    return APIClient(enforce_csrf_checks=True)


def csrf_headers(client: APIClient) -> dict:
    if "csrftoken" not in client.cookies:
        assert client.get("/api/auth/csrf").status_code == 204
    return {"HTTP_X_CSRFTOKEN": client.cookies["csrftoken"].value}


def login(client: APIClient, email=EMAIL, password=PASSWORD):
    return client.post(
        "/api/auth/login",
        {"email": email, "password": password},
        format="json",
        **csrf_headers(client),
    )


# ── connexion ────────────────────────────────────────────────────────────────
def test_login_ok_ouvre_une_session():
    user = make_user()
    c = csrf_client()
    r = login(c)
    assert r.status_code == 200
    assert r.json() == {
        "data": {"user": {"id": str(user.id), "email": EMAIL, "name": "Jean", "role": "COMMERCIAL"}}
    }
    assert "password" not in r.content.decode()
    assert c.cookies["sessionid"]["httponly"]
    assert "no-store" in r["Cache-Control"]
    user.refresh_from_db()
    assert user.last_login is not None


def test_login_email_insensible_a_la_casse_et_aux_espaces():
    make_user()
    assert login(csrf_client(), email="  Commercial@GTV.ga ").status_code == 200


def test_login_mauvais_mot_de_passe():
    make_user()
    r = login(csrf_client(), password="mauvais")
    assert r.status_code == 401
    assert r.json() == {
        "error": {"code": "INVALID_CREDENTIALS", "message": "Identifiants incorrects"}
    }
    assert "sessionid" not in r.cookies


def test_anti_enumeration_meme_reponse_et_hash_factice():
    make_user()
    known = login(csrf_client(), password="mauvais")
    with mock.patch("accounts.views.check_password", wraps=lambda *a: False) as dummy:
        unknown = login(csrf_client(), email="inconnu@gtv.ga")
    assert (unknown.status_code, unknown.json()) == (known.status_code, known.json())
    assert dummy.call_count == 1  # un hash est comparé même si l'email n'existe pas


def test_compte_desactive_403_seulement_apres_bon_mot_de_passe():
    make_user(is_active=False)
    bad = login(csrf_client(), password="mauvais")
    assert bad.status_code == 401 and bad.json()["error"]["code"] == "INVALID_CREDENTIALS"
    good = login(csrf_client())
    assert good.status_code == 403
    assert good.json()["error"]["code"] == "ACCOUNT_DISABLED"
    assert "sessionid" not in good.cookies


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({}, "Email et mot de passe requis"),
        ({"email": EMAIL}, "Email et mot de passe requis"),
        ({"email": 12, "password": "x"}, "Email et mot de passe requis"),
        ({"email": "pas-un-email", "password": "x"}, "Adresse email invalide"),
        ({"email": "a@" + "b" * 150, "password": "x"}, "Adresse email invalide"),
        ({"email": EMAIL, "password": ""}, "Mot de passe invalide"),
        ({"email": EMAIL, "password": "x" * 129}, "Mot de passe invalide"),
    ],
)
def test_login_validation(payload, message):
    c = csrf_client()
    r = c.post("/api/auth/login", payload, format="json", **csrf_headers(c))
    assert r.status_code == 400
    assert r.json()["error"] == {"code": "VALIDATION_ERROR", "message": message}


# ── /me et logout ────────────────────────────────────────────────────────────
def test_me_sans_session_401():
    r = APIClient().get("/api/auth/me")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "UNAUTHENTICATED"
    assert "no-store" in r["Cache-Control"]


def test_me_avec_session():
    make_user(Role.ADMIN)
    c = csrf_client()
    login(c)
    r = c.get("/api/auth/me")
    assert r.status_code == 200
    assert r.json()["data"]["user"]["role"] == "ADMIN"


def test_logout_detruit_la_session_cote_serveur():
    make_user()
    c = csrf_client()
    login(c)
    old_session = c.cookies["sessionid"].value
    r = c.post("/api/auth/logout", {}, format="json", **csrf_headers(c))
    assert r.status_code == 204 and r.content == b""
    assert c.get("/api/auth/me").status_code == 401
    # l'ancien cookie, rejoué, ne marche plus : la session n'existe plus en base
    replay = csrf_client()
    replay.cookies["sessionid"] = old_session
    assert replay.get("/api/auth/me").status_code == 401


def test_logout_sans_session_reste_204():
    c = csrf_client()
    assert c.post("/api/auth/logout", {}, format="json", **csrf_headers(c)).status_code == 204


# ── CSRF ─────────────────────────────────────────────────────────────────────
def test_csrf_endpoint_pose_le_cookie():
    r = APIClient().get("/api/auth/csrf")
    assert r.status_code == 204
    assert r.cookies["csrftoken"].value
    assert "no-store" in r["Cache-Control"]


def test_login_sans_jeton_csrf_refuse():
    make_user()
    r = csrf_client().post("/api/auth/login", {"email": EMAIL, "password": PASSWORD}, format="json")
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "CSRF_FAILED"


def test_logout_sans_jeton_csrf_refuse_403():
    make_user()
    c = csrf_client()
    login(c)
    r = c.post("/api/auth/logout", {}, format="json")  # session valide mais pas d'en-tête
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "CSRF_FAILED"
    assert c.get("/api/auth/me").status_code == 200  # et la session n'a pas été détruite


def test_le_jeton_csrf_change_apres_login():
    make_user()
    c = csrf_client()
    before = csrf_headers(c)["HTTP_X_CSRFTOKEN"]
    login(c)
    after = c.cookies["csrftoken"].value
    assert after != before
    assert c.post("/api/auth/logout", {}, format="json", HTTP_X_CSRFTOKEN=after).status_code == 204


# ── révocation de session ────────────────────────────────────────────────────
def test_session_invalidee_si_le_compte_est_desactive():
    user = make_user()
    c = csrf_client()
    login(c)
    assert c.get("/api/auth/me").status_code == 200
    user.is_active = False
    user.save()
    assert c.get("/api/auth/me").status_code == 401


def test_session_invalidee_si_le_mot_de_passe_change():
    user = make_user()
    c = csrf_client()
    login(c)
    user.set_password("Un-Autre-Mot-de-passe-9")
    user.save()
    assert c.get("/api/auth/me").status_code == 401


# ── audit ────────────────────────────────────────────────────────────────────
def audit_actions(user) -> list[str]:
    return list(
        AuditLog.objects.filter(user=user).order_by("occurred_at").values_list("action", flat=True)
    )


def test_audit_login_logout_et_echecs():
    user = make_user()
    c = csrf_client()
    login(c, password="mauvais")
    login(c)
    c.post("/api/auth/logout", {}, format="json", **csrf_headers(c))
    assert audit_actions(user) == ["LOGIN_FAILED", "LOGIN_SUCCESS", "LOGOUT"]
    entry = AuditLog.objects.filter(action="LOGIN_SUCCESS").get()
    assert entry.entity == "user" and entry.entity_id == user.id and entry.ip == "127.0.0.1"


def test_audit_compte_inactif():
    user = make_user(is_active=False)
    login(csrf_client())
    assert audit_actions(user) == ["LOGIN_DENIED_INACTIVE"]


def test_email_inconnu_pas_d_audit():
    login(csrf_client(), email="inconnu@gtv.ga")
    assert AuditLog.objects.count() == 0


def test_echec_d_audit_ne_bloque_jamais_la_connexion():
    make_user()
    with mock.patch("core.audit.AuditLog.objects.create", side_effect=RuntimeError("base KO")):
        r = login(csrf_client())
    assert r.status_code == 200


# ── IP derrière un proxy ─────────────────────────────────────────────────────
def test_ip_proxy_de_confiance_lit_la_derniere_adresse(settings):
    settings.TRUST_PROXY = True
    make_user()
    c = csrf_client()
    c.post(
        "/api/auth/login",
        {"email": EMAIL, "password": PASSWORD},
        format="json",
        HTTP_X_FORWARDED_FOR="6.6.6.6, 203.0.113.7",
        **csrf_headers(c),
    )
    assert AuditLog.objects.get(action="LOGIN_SUCCESS").ip == "203.0.113.7"


def test_x_forwarded_for_ignore_sans_trust_proxy():
    make_user()
    c = csrf_client()
    c.post(
        "/api/auth/login",
        {"email": EMAIL, "password": PASSWORD},
        format="json",
        HTTP_X_FORWARDED_FOR="6.6.6.6",
        **csrf_headers(c),
    )
    assert AuditLog.objects.get(action="LOGIN_SUCCESS").ip == "127.0.0.1"
