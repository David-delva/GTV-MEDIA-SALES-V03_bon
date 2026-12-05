"""Mot de passe de l'espace client : génération par e-mail, connexion, modification."""

import re
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import Notification
from crm.models import Client

pytestmark = pytest.mark.django_db

EMAIL = "compta@acme.ga"
NEW = "Nouveau-Secret-2026"


@pytest.fixture
def company():
    return Client.objects.create(name="ACME", email=EMAIL)


def _generate(capture, mailoutbox) -> str:
    with capture(execute=True):
        r = APIClient().post("/api/portal/password-request", {"email": EMAIL}, format="json")
    assert r.status_code == 202
    return re.search(r"^[A-Za-z0-9]{12}$", mailoutbox[-1].body, re.M).group(0)


def _login(password, api=None):
    return (api or APIClient()).post("/api/portal/login-password", {"email": EMAIL, "password": password},
                                     format="json")


def test_generer_se_connecter_modifier(company, django_capture_on_commit_callbacks, mailoutbox):
    password = _generate(django_capture_on_commit_callbacks, mailoutbox)
    assert password not in str(list(Notification.objects.values_list("payload", flat=True)))
    api = APIClient()
    assert _login(password, api).status_code == 200
    assert api.get("/api/portal/me").json()["data"]["hasPassword"] is True
    wrong = api.post("/api/portal/password", {"currentPassword": "faux", "newPassword": NEW}, format="json")
    assert wrong.status_code == 400
    short = api.post("/api/portal/password", {"currentPassword": password, "newPassword": "abc"}, format="json")
    assert short.status_code == 400
    ok = api.post("/api/portal/password", {"currentPassword": password, "newPassword": NEW}, format="json")
    assert ok.status_code == 204, ok.content
    assert _login(NEW).status_code == 200
    assert _login(password).status_code == 400


def test_une_demande_ne_coupe_pas_le_mot_de_passe_actuel(company, django_capture_on_commit_callbacks, mailoutbox):
    first = _generate(django_capture_on_commit_callbacks, mailoutbox)
    assert _login(first).status_code == 200
    _generate(django_capture_on_commit_callbacks, mailoutbox)
    assert _login(first).status_code == 200


def test_envois_espaces_expiration_et_adresse_inconnue(company, django_capture_on_commit_callbacks, mailoutbox):
    password = _generate(django_capture_on_commit_callbacks, mailoutbox)
    _generate(django_capture_on_commit_callbacks, mailoutbox)
    assert len(mailoutbox) == 1  # pas de second envoi dans la minute
    Client.objects.filter(pk=company.pk).update(pending_password_expires_at=timezone.now() - timedelta(minutes=1))
    assert _login(password).status_code == 400
    r = APIClient().post("/api/portal/password-request", {"email": "inconnu@x.ga"}, format="json")
    assert r.status_code == 202 and len(mailoutbox) == 1


def test_verrouillage_apres_cinq_echecs(company, django_capture_on_commit_callbacks, mailoutbox):
    password = _generate(django_capture_on_commit_callbacks, mailoutbox)
    for _ in range(5):
        _login("faux")
    assert _login(password).status_code == 400
