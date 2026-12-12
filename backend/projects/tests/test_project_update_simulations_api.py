"""PATCH /api/projects/:id et simulations sauvegardées (GET/POST /api/projects/:id/simulations)."""

from decimal import Decimal

import pytest

from accounts.models import Role
from core.models import AuditLog, Setting
from core.tests.factories import (
    client_for,
    create_client,
    create_project,
    create_user,
    setup_catalog,
)
from projects.models import Simulation

pytestmark = pytest.mark.django_db


@pytest.fixture
def ctx():
    admin = create_user(Role.ADMIN)
    owner = create_user(Role.COMMERCIAL)
    cat = setup_catalog(admin)
    project = create_project(owner, cat["card"], budget_target=Decimal("2000000"))
    return {"admin": admin, "owner": owner, "project": project, **cat}


def _line(cat, key="a", **extra):
    fmt, daypart = (cat["fmt_a"], "PRIME") if key == "a" else (cat["fmt_b"], "DAY")
    return {"formatId": str(fmt.id), "daypart": daypart, "channel": "GTV1", "quantity": 2, **extra}


# ── PATCH /projects/:id ──────────────────────────────────────────────────────
def test_proprietaire_modifie_son_brouillon(ctx):
    new_client = create_client("Autre annonceur")
    r = client_for(ctx["owner"]).patch(
        f"/api/projects/{ctx['project'].id}",
        {
            "title": "Titre revu",
            "clientId": str(new_client.id),
            "budgetTarget": 1500000,
            "campaignStart": "2026-03-01",
            "campaignEnd": "2026-03-31",
        },
    )
    assert r.status_code == 200, r.content
    body = r.json()["data"]
    assert body["title"] == "Titre revu" and body["clientName"] == "Autre annonceur"
    assert body["budgetTarget"] == 1500000 and body["campaignEnd"] == "2026-03-31"
    assert AuditLog.objects.filter(action="PROJECT_UPDATED", entity_id=ctx["project"].id).exists()


def test_dates_incoherentes_avec_les_valeurs_existantes(ctx):
    p = ctx["project"]
    p.campaign_start = "2026-05-10"
    p.save()
    r = client_for(ctx["owner"]).patch(f"/api/projects/{p.id}", {"campaignEnd": "2026-05-01"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_projet_soumis_non_modifiable(ctx):
    p = ctx["project"]
    p.status = "SUBMITTED"
    p.save()
    r = client_for(ctx["owner"]).patch(f"/api/projects/{p.id}", {"title": "x"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "PROJECT_LOCKED"


def test_autre_commercial_ne_voit_pas_le_projet(ctx):
    r = client_for(create_user(Role.COMMERCIAL)).patch(
        f"/api/projects/{ctx['project'].id}", {"title": "x"}
    )
    assert r.status_code == 404


# ── simulations ──────────────────────────────────────────────────────────────
def test_enregistrement_prix_relus_dans_la_grille_et_totaux(ctx):
    Setting.objects.update_or_create(key="tva_rate", defaults={"value": 18})
    scoring = {"score": 72, "mode": "COMPLET", "missingCriteria": []}
    r = client_for(ctx["owner"]).post(
        f"/api/projects/{ctx['project'].id}/simulations",
        {
            "label": "Version 1",
            "lines": [
                _line(ctx, "a", discountPct=10, isLocked=True, scoring=scoring),
                _line(ctx, "b", quantity=3),
            ],
        },
    )
    assert r.status_code == 201, r.content
    body = r.json()["data"]
    # a : 500 000 × 2 × 0,90 = 900 000 ; b : 300 000 × 3 = 900 000
    assert body["totalGross"] == 1_900_000 and body["totalHt"] == 1_800_000
    assert body["totalTtc"] == 2_124_000 and body["tvaRate"] == 18
    first = body["lines"][0]
    assert first["formatLabel"] == "Spot 30 s" and first["grossPriceUnit"] == 500_000
    assert (
        first["discountMaxPct"] == 15 and first["isLocked"] is True and first["netTotal"] == 900_000
    )
    assert first["scoring"]["missingCriteria"] == []  # restitué en camelCase
    sim = Simulation.objects.get()
    assert sim.rate_card_id == ctx["card"].id and sim.total_ht == Decimal("1800000.00")


def test_liste_des_simulations_recentes_en_tete(ctx):
    c = client_for(ctx["owner"])
    url = f"/api/projects/{ctx['project'].id}/simulations"
    c.post(url, {"label": "v1", "lines": [_line(ctx)]})
    c.post(url, {"label": "v2", "lines": [_line(ctx), _line(ctx, "b")]})
    data = client_for(create_user(Role.DG)).get(url).json()["data"]
    assert [s["label"] for s in data] == ["v2", "v1"]


def test_remise_au_dela_du_plafond_refusee(ctx):
    r = client_for(ctx["owner"]).post(
        f"/api/projects/{ctx['project'].id}/simulations", {"lines": [_line(ctx, discountPct=20)]}
    )
    assert r.status_code == 400 and r.json()["error"]["code"] == "DISCOUNT_EXCEEDED"


def test_option_hors_grille_refusee(ctx):
    r = client_for(ctx["owner"]).post(
        f"/api/projects/{ctx['project'].id}/simulations",
        {"lines": [_line(ctx, channel="AUTRE_CHAINE")]},
    )
    assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_SELECTION"


def test_option_en_double_refusee(ctx):
    r = client_for(ctx["owner"]).post(
        f"/api/projects/{ctx['project'].id}/simulations", {"lines": [_line(ctx), _line(ctx)]}
    )
    assert r.status_code == 400 and r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_plan_vide_accepte_et_projet_soumis_refuse(ctx):
    c = client_for(ctx["owner"])
    url = f"/api/projects/{ctx['project'].id}/simulations"
    assert c.post(url, {"lines": []}).status_code == 201
    ctx["project"].status = "SUBMITTED"
    ctx["project"].save()
    r = c.post(url, {"lines": [_line(ctx)]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "PROJECT_LOCKED"


def test_lecteur_ne_peut_pas_enregistrer(ctx):
    r = client_for(create_user(Role.DG)).post(
        f"/api/projects/{ctx['project'].id}/simulations", {"lines": [_line(ctx)]}
    )
    assert r.status_code == 403
