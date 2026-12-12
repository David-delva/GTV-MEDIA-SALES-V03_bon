"""Soumission d'une demande -> accusé de réception ; la fiche client et l'accès portail
ne sont créés qu'à la qualification (découplage visiteur/CRM)."""

import re

import pytest
from rest_framework.test import APIClient

from api.tests import test_public_api
from crm.models import Advertiser, Client

pytestmark = pytest.mark.django_db

ctx = test_public_api.ctx  # fixture partagée
submit = test_public_api.submit

LINK = re.compile(r"/espace-client/connexion/([A-Za-z0-9_-]+)")


def test_soumission_sans_fiche_client_ni_acces_portail(
    ctx, django_capture_on_commit_callbacks, mailoutbox
):
    with django_capture_on_commit_callbacks(execute=True):
        assert submit(ctx).status_code == 201
    assert Client.objects.count() == 0
    assert Advertiser.objects.count() == 1
    assert len(mailoutbox) == 1
    ack = mailoutbox[0]
    assert "/demande/" in ack.body and LINK.search(ack.body) is None
    assert "espace client" not in ack.subject.lower()


def test_deuxieme_demande_ne_cree_toujours_pas_de_fiche(
    ctx, django_capture_on_commit_callbacks, mailoutbox
):
    for _ in range(2):
        with django_capture_on_commit_callbacks(execute=True):
            assert submit(ctx).status_code == 201
    assert Client.objects.count() == 0
    assert Advertiser.objects.count() == 2


def test_connexion_par_numero_supprimee():
    r = APIClient().post(
        "/api/portal/login-code", {"email": "awa@acme.ga", "code": "x"}, format="json"
    )
    assert r.status_code == 404
