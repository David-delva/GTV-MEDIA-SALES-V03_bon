"""Soumission d'une demande -> fiche client + numéro de connexion envoyé par e-mail -> connexion."""

import re

import pytest
from rest_framework.test import APIClient

from api.tests import test_public_api
from core.models import Notification
from crm.models import Client

pytestmark = pytest.mark.django_db

ctx = test_public_api.ctx  # fixture partagée
submit = test_public_api.submit

CODE = re.compile(r"GTV-[A-Z0-9]{4}-[A-Z0-9]{4}")


def _submit_and_get_code(ctx, capture, mailoutbox):
    with capture(execute=True):
        assert submit(ctx).status_code == 201
    welcome = [m for m in mailoutbox if "espace client" in m.subject.lower()]
    assert len(welcome) == 1 and welcome[0].to == ["awa@acme.ga"]
    return CODE.search(welcome[0].body).group(0), welcome[0].body


def test_soumission_envoie_numero_et_connexion_possible(ctx, django_capture_on_commit_callbacks, mailoutbox):
    code, body = _submit_and_get_code(ctx, django_capture_on_commit_callbacks, mailoutbox)
    assert "/espace-client/connexion/" in body
    client = Client.objects.get(email="awa@acme.ga")
    assert client.access_code_hash and code not in client.access_code_hash
    # le numéro n'est jamais stocké en clair dans la file de notifications
    assert code not in str(list(Notification.objects.values_list("payload", flat=True)))

    api = APIClient()
    bad = api.post("/api/portal/login-code", {"email": "awa@acme.ga", "code": "GTV-AAAA-AAAA"}, format="json")
    assert bad.status_code == 400
    ok = api.post("/api/portal/login-code", {"email": "AWA@acme.ga", "code": code.lower()}, format="json")
    assert ok.status_code == 200, ok.content
    assert api.get("/api/portal/me").json()["data"]["client"]["name"] == "ACME SA"


def test_verrouillage_apres_echecs(ctx, django_capture_on_commit_callbacks, mailoutbox):
    code, _ = _submit_and_get_code(ctx, django_capture_on_commit_callbacks, mailoutbox)
    api = APIClient()
    for _ in range(5):
        api.post("/api/portal/login-code", {"email": "awa@acme.ga", "code": "GTV-AAAA-AAAA"}, format="json")
    r = api.post("/api/portal/login-code", {"email": "awa@acme.ga", "code": code}, format="json")
    assert r.status_code == 400  # verrouillé 15 min même avec le bon numéro


def test_deuxieme_demande_ne_reinitialise_pas_le_numero(ctx, django_capture_on_commit_callbacks, mailoutbox):
    code, _ = _submit_and_get_code(ctx, django_capture_on_commit_callbacks, mailoutbox)
    with django_capture_on_commit_callbacks(execute=True):
        submit(ctx)
    assert Client.objects.filter(email="awa@acme.ga").count() == 1
    assert not CODE.search(mailoutbox[-1].body)
    r = APIClient().post("/api/portal/login-code", {"email": "awa@acme.ga", "code": code}, format="json")
    assert r.status_code == 200
