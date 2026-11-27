# backend/accounts/tests/test_login_throttle.py
"""Limiteur de tentatives de connexion (5 par IP+email, 30 par IP, fenêtre de 15 min)."""

import time
from unittest import mock

import pytest
from rest_framework.test import APIClient

from accounts.models import Role, User
from accounts.throttling import AttemptCounter

pytestmark = pytest.mark.django_db

PASSWORD = "Str0ng-Passw0rd!"
EMAIL = "commercial@gtv.ga"


def attempt(client: APIClient, email=EMAIL, password="mauvais"):
    client.get("/api/auth/csrf")
    return client.post(
        "/api/auth/login",
        {"email": email, "password": password},
        format="json",
        HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
    )


@pytest.fixture
def user():
    return User.objects.create_user(
        email=EMAIL, password=PASSWORD, name="Jean", role=Role.COMMERCIAL
    )


@pytest.fixture
def client():
    return APIClient(enforce_csrf_checks=True)


# ── AttemptCounter (unité) ───────────────────────────────────────────────────
def test_compteur_bloque_au_seuil_puis_se_libere():
    counter = AttemptCounter("test", max_attempts=3, window=60)
    for _ in range(2):
        counter.record_failure("k")
    assert counter.retry_after("k") == 0
    counter.record_failure("k")
    assert 0 < counter.retry_after("k") <= 60
    assert counter.retry_after("autre") == 0
    with mock.patch("time.time", return_value=time.time() + 61):
        assert counter.retry_after("k") == 0


def test_compteur_reset():
    counter = AttemptCounter("test", max_attempts=1, window=60)
    counter.record_failure("k")
    assert counter.retry_after("k") > 0
    counter.reset("k")
    assert counter.retry_after("k") == 0


# ── via l'API ────────────────────────────────────────────────────────────────
def test_6e_echec_meme_ip_meme_email_429(user, client):
    for _ in range(5):
        assert attempt(client).status_code == 401
    r = attempt(client)
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "TOO_MANY_ATTEMPTS"
    assert 0 < int(r["Retry-After"]) <= 900
    assert "minute" in r.json()["error"]["message"]


def test_meme_le_bon_mot_de_passe_est_refuse_pendant_le_blocage(user, client):
    for _ in range(5):
        attempt(client)
    assert attempt(client, password=PASSWORD).status_code == 429


def test_deblocage_apres_la_fenetre(user, client):
    for _ in range(5):
        attempt(client)
    with mock.patch("time.time", return_value=time.time() + 16 * 60):
        assert attempt(client, password=PASSWORD).status_code == 200


def test_connexion_reussie_remet_le_compteur_a_zero(user, client):
    for _ in range(4):
        attempt(client)
    assert attempt(client, password=PASSWORD).status_code == 200
    client.cookies.clear()
    for _ in range(5):
        assert attempt(client).status_code == 401  # il reste 5 essais, pas 1


def test_autre_email_non_bloque_par_le_blocage_d_un_compte(user, client):
    for _ in range(5):
        attempt(client)
    assert attempt(client, email="autre@gtv.ga").status_code == 401


def test_30_echecs_depuis_une_ip_bloquent_toute_l_ip(user, client):
    for i in range(30):
        assert attempt(client, email=f"user{i}@gtv.ga").status_code == 401
    assert attempt(client, email="encore-un-autre@gtv.ga").status_code == 429
    assert attempt(client, password=PASSWORD).status_code == 429


def test_une_autre_ip_n_est_pas_bloquee(user, client):
    for _ in range(5):
        attempt(client)
    other = APIClient(enforce_csrf_checks=True, REMOTE_ADDR="198.51.100.9")
    assert attempt(other, password=PASSWORD).status_code == 200


def test_compte_inactif_ne_compte_pas_comme_echec(client):
    User.objects.create_user(
        email=EMAIL, password=PASSWORD, name="Jean", role=Role.COMMERCIAL, is_active=False
    )
    for _ in range(8):
        assert attempt(client, password=PASSWORD).status_code == 403
