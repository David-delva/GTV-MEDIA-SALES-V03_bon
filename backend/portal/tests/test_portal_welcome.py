"""Soumission d'une demande -> fiche client + lien de connexion envoyé par e-mail."""

import re

import pytest
from rest_framework.test import APIClient

from api.tests import test_public_api
from crm.models import Client

pytestmark = pytest.mark.django_db

ctx = test_public_api.ctx  # fixture partagée
submit = test_public_api.submit

LINK = re.compile(r"/espace-client/connexion/([A-Za-z0-9_-]+)")


def test_soumission_envoie_un_lien_sans_numero(ctx, django_capture_on_commit_callbacks, mailoutbox):
    with django_capture_on_commit_callbacks(execute=True):
        assert submit(ctx).status_code == 201
    welcome = [m for m in mailoutbox if "espace client" in m.subject.lower()]
    assert len(welcome) == 1 and welcome[0].to == ["awa@acme.ga"]
    assert "numéro de connexion" not in welcome[0].body.lower()
    api = APIClient()
    r = api.post("/api/portal/login", {"token": LINK.search(welcome[0].body).group(1)}, format="json")
    assert r.status_code == 200, r.content
    assert api.get("/api/portal/me").json()["data"]["client"]["name"] == "ACME SA"


def test_deuxieme_demande_reutilise_la_fiche(ctx, django_capture_on_commit_callbacks, mailoutbox):
    for _ in range(2):
        with django_capture_on_commit_callbacks(execute=True):
            assert submit(ctx).status_code == 201
    assert Client.objects.filter(email="awa@acme.ga").count() == 1


def test_connexion_par_numero_supprimee():
    r = APIClient().post("/api/portal/login-code", {"email": "awa@acme.ga", "code": "x"}, format="json")
    assert r.status_code == 404
