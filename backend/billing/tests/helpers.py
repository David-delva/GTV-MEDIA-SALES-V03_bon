"""Mise en place commune des tests de vente : projet soumis avec un plan, devis, facture."""

from decimal import Decimal

from accounts.models import Role
from core.models import Setting
from core.tests.factories import (
    client_for,
    create_client,
    create_project,
    create_user,
    setup_catalog,
)


def sales_context(tva="18"):
    Setting.objects.update_or_create(key="tva_rate", defaults={"value": float(tva)})
    admin = create_user(Role.ADMIN)
    owner = create_user(Role.COMMERCIAL)
    cat = setup_catalog(admin)
    client = create_client(
        "Banque Atlantique",
        email="compta@banque.ga",
        address="Bd Triomphal",
        city="Libreville",
        tax_id="NIF-123",
        legal_name="Banque Atlantique SA",
    )
    project = create_project(owner, cat["card"], client=client, title="Campagne rentrée")
    api = client_for(owner)
    lines = [
        {
            "formatId": str(cat["fmt_a"].id),
            "daypart": "PRIME",
            "channel": "GTV1",
            "quantity": 4,
            "discountPct": 10,
            "isLocked": False,
        },
        {
            "formatId": str(cat["fmt_b"].id),
            "daypart": "DAY",
            "channel": "GTV1",
            "quantity": 2,
            "discountPct": 0,
            "isLocked": False,
        },
    ]
    r = api.post(f"/api/projects/{project.id}/simulations", {"lines": lines})
    assert r.status_code == 201, r.content
    r = api.post(f"/api/projects/{project.id}/submit", {"scoringSnapshot": {"lines": []}})
    assert r.status_code == 200, r.content
    return {"admin": admin, "owner": owner, "client": client, "project": project, "api": api, **cat}


# 4 × 500 000 × 0,90 = 1 800 000 ; 2 × 300 000 = 600 000 → HT 2 400 000 ; TVA 18 % 432 000
EXPECTED_HT = Decimal("2400000.00")
EXPECTED_TVA = Decimal("432000.00")
EXPECTED_TTC = Decimal("2832000.00")


def make_quote(ctx, *, send=True, accept=False):
    api = ctx["api"]
    r = api.post(f"/api/projects/{ctx['project'].id}/quotes", {})
    assert r.status_code == 201, r.content
    quote = r.json()["data"]
    if send:
        r = api.post(f"/api/quotes/{quote['id']}/send", {})
        assert r.status_code == 200, r.content
        quote = r.json()["data"]
    if accept:
        r = api.post(f"/api/quotes/{quote['id']}/decision", {"decision": "ACCEPT"})
        assert r.status_code == 200, r.content
        quote = r.json()["data"]
    return quote


def make_invoice(ctx):
    quote = make_quote(ctx, accept=True)
    r = ctx["api"].post(f"/api/quotes/{quote['id']}/invoice", {})
    assert r.status_code == 201, r.content
    return r.json()["data"]
