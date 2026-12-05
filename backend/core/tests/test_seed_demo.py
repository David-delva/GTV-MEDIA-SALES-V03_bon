"""Commande ``seed_demo`` : idempotente, et l'application est utilisable juste après."""

from io import StringIO

import pytest
from django.core.management import CommandError, call_command

from accounts.models import Role, User
from core.tests.factories import client_for, create_user
from pricing.models import RateCard

pytestmark = pytest.mark.django_db


def test_idempotente_et_parcours_utilisable(settings):
    settings.DEBUG = True
    call_command("seed_demo", "--with-users", stdout=StringIO())
    counts = (User.objects.count(), RateCard.objects.count())
    call_command("seed_demo", "--with-users", stdout=StringIO())
    assert (User.objects.count(), RateCard.objects.count()) == counts

    commercial = User.objects.get(email="commercial@gtv.ga")
    c = client_for(commercial)
    card = c.get("/api/rate-cards/active").json()["data"]
    assert len(card["lines"]) > 0
    segments = c.get(f"/api/audience/segments/all?rateCardId={card['id']}").json()["data"]
    assert "FEMMES_25_49" in segments
    client_id = c.get("/api/clients").json()["data"][0]["id"]
    assert c.post("/api/projects", {"title": "Démo", "clientId": client_id}).status_code == 201
    catalog = client_for().get("/api/public/catalog").json()["data"]
    assert catalog["rateCard"]["id"] == card["id"] and catalog["segments"]


def test_comptes_refuses_hors_debug(settings):
    settings.DEBUG = False
    with pytest.raises(CommandError):
        call_command("seed_demo", "--with-users")


def test_sans_admin_refuse(settings):
    create_user(Role.COMMERCIAL)
    with pytest.raises(CommandError):
        call_command("seed_demo")


def test_historique_ventes_refuse_hors_debug(settings):
    settings.DEBUG = False
    with pytest.raises(CommandError):
        call_command("seed_demo", "--with-sales", "--with-users", "--force")


def test_historique_ventes_cree_devis_factures_paiements(settings):
    from billing.models import Invoice, Payment
    from quotes.models import Quote

    settings.DEBUG = True
    call_command("seed_demo", "--with-users", "--with-sales", stdout=StringIO())
    assert Quote.objects.filter(reference__isnull=False).count() >= 10
    assert Invoice.objects.exists() and Payment.objects.exists()
    counts = (Quote.objects.count(), Invoice.objects.count())
    call_command("seed_demo", "--with-users", "--with-sales", stdout=StringIO())  # idempotent
    assert (Quote.objects.count(), Invoice.objects.count()) == counts
