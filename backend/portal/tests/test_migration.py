"""Reprise de l'ancien accès « entreprise » (``portal.0002``) et règle « une entreprise = un compte »
(``portal.0003``)."""

import importlib

import pytest
from django.apps import apps
from django.contrib.auth.hashers import make_password
from rest_framework.test import APIClient

from core.tests.factories import create_client
from crm.models import Advertiser, Contact
from portal.models import PortalMembership, PortalUser
from portal.tests.helpers import trust_device

pytestmark = pytest.mark.django_db

migration = importlib.import_module("portal.migrations.0002_import_existing_access")
dedupe = importlib.import_module("portal.migrations.0003_one_account_per_client")


class _Apps:
    """Les colonnes supprimées ensuite (``Client.password_hash``) sont simulées sur des objets réels."""

    def __init__(self, hashes):
        self.hashes = hashes

    def get_model(self, app, name):
        model = apps.get_model(app, name)
        if name != "Client":
            return model
        hashes = self.hashes

        class Proxy:
            objects = _Manager(model, hashes)

        return Proxy


class _Manager:
    def __init__(self, model, hashes):
        self.model, self.hashes = model, hashes

    def exclude(self, **kw):
        return _QS(self.model.objects.exclude(**kw), self.hashes)


class _QS:
    def __init__(self, qs, hashes):
        self.qs, self.hashes = qs, hashes

    def exclude(self, **kw):
        return _QS(self.qs.exclude(**kw), self.hashes)

    def iterator(self):
        for client in self.qs:
            client.password_hash = self.hashes.get(client.pk, "")
            yield client


def test_reprise_un_compte_par_entreprise_et_par_adresse():
    acme = create_client("ACME", email="Compta@Acme.ga")
    create_client("Sans e-mail", email=None)
    adv = Advertiser.objects.create(company_name="ACME", client=acme)
    Contact.objects.create(
        advertiser=adv, full_name="Awa", email="awa@acme.ga"
    )  # ACME a déjà son compte
    bravo = create_client("Bravo", email=None)
    Contact.objects.create(
        advertiser=Advertiser.objects.create(company_name="Bravo", client=bravo),
        full_name="Boris",
        email="boris@bravo.ga",
    )  # Bravo : premier contact
    charlie = create_client("Charlie", email="compta@acme.ga")  # adresse déjà prise par ACME

    migration.forwards(_Apps({acme.pk: make_password("Ancien-Secret-2025")}), None)

    owner = PortalUser.objects.get(email="compta@acme.ga")
    assert owner.is_activated and owner.email_verified_at
    assert list(
        PortalMembership.objects.filter(client=acme).values_list("user__email", flat=True)
    ) == ["compta@acme.ga"]
    boris = PortalUser.objects.get(email="boris@bravo.ga")
    assert not boris.is_activated and boris.full_name == "Boris"
    assert PortalMembership.objects.get(client=bravo).user == boris
    assert not PortalMembership.objects.filter(client=charlie).exists()
    assert not PortalUser.objects.filter(email="awa@acme.ga").exists()
    assert PortalUser.objects.count() == 2

    # L'ancien mot de passe fonctionne toujours (le code e-mail est demandé sur un nouvel appareil).
    r = APIClient().post(
        "/api/portal/login",
        {"email": "compta@acme.ga", "password": "Ancien-Secret-2025"},
        format="json",
    )
    assert r.status_code == 200 and r.json()["data"]["step"] == "otp"
    api = APIClient()
    trust_device(api, owner)
    r = api.post(
        "/api/portal/login",
        {"email": "compta@acme.ga", "password": "Ancien-Secret-2025"},
        format="json",
    )
    assert r.json()["data"]["step"] == "done"

    migration.forwards(_Apps({}), None)  # rejouable sans doublon
    assert PortalUser.objects.count() == 2 and PortalMembership.objects.count() == 2


def test_doublons_existants_le_plus_ancien_est_garde():
    rows = [
        ("m1", "u1", "c1"),
        ("m2", "u2", "c1"),
        ("m3", "u1", "c2"),
        ("m4", "u3", "c3"),
        ("m5", "u4", "c2"),
    ]
    # m2 : entreprise c1 déjà prise ; m3 : adresse u1 déjà prise ; m5 : c2 encore libre -> gardé
    assert dedupe.accesses_to_revoke(rows) == ["m2", "m3"]
