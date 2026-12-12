# backend/pricing/tests/test_rate_card_api.py
"""Tests des routes de grilles tarifaires (J2 à J6, J10)."""

import pytest

from accounts.models import Role
from core.models import AuditLog
from core.tests.factories import (
    client_for,
    create_format,
    create_line,
    create_rate_card,
    create_user,
    setup_catalog,
)
from pricing.models import RateCard, RateCardLine

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin():
    return create_user(Role.ADMIN)


def line_payload(fmt, **over):
    return {
        "formatId": str(fmt.id),
        "daypart": "PRIME",
        "channel": "GTV1",
        "grossPrice": 450000,
        "discountMaxPct": 10,
        "currency": "xaf",
        "isNegotiable": True,
        **over,
    }


# ── lecture ──────────────────────────────────────────────────────────────────
def test_grille_active_format_dto_camelcase(admin):
    ctx = setup_catalog(admin)
    r = client_for(create_user(Role.DG)).get("/api/rate-cards/active")
    assert r.status_code == 200
    data = r.json()["data"]
    assert set(data) == {"id", "name", "validFrom", "lines"}
    assert data["id"] == str(ctx["card"].id)
    line = next(ln for ln in data["lines"] if ln["formatId"] == str(ctx["fmt_a"].id))
    assert line == {
        "id": str(ctx["line_a"].id),
        "formatId": str(ctx["fmt_a"].id),
        "daypart": "PRIME",
        "channel": "GTV1",
        "grossPrice": 500000.0,
        "discountMaxPct": 15.0,
        "currency": "FCFA",
        "isNegotiable": True,
    }
    assert isinstance(line["grossPrice"], (int, float))  # un nombre JSON, pas une chaîne


def test_grille_active_absente_donne_404_explicite(admin):
    create_rate_card(admin, status="DRAFT")
    r = client_for(admin).get("/api/rate-cards/active")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "NO_ACTIVE_RATE_CARD"


def test_grille_active_exige_une_connexion():
    assert client_for().get("/api/rate-cards/active").status_code == 401


def test_liste_admin_reservee_aux_admins(admin):
    setup_catalog(admin)
    assert client_for(create_user(Role.COMMERCIAL)).get("/api/admin/rate-cards").status_code == 403
    assert client_for().get("/api/admin/rate-cards").status_code == 401
    r = client_for(admin).get("/api/admin/rate-cards")
    assert r.status_code == 200
    card = r.json()["data"][0]
    assert {
        "id",
        "name",
        "validFrom",
        "validTo",
        "status",
        "isDefault",
        "createdAt",
        "lines",
    } <= set(card)


# ── création ─────────────────────────────────────────────────────────────────
def test_creation_en_brouillon_avec_audit(admin):
    r = client_for(admin).post(
        "/api/rate-cards", {"name": "Grille 2027", "validFrom": "2027-01-01"}
    )
    assert r.status_code == 201
    card = RateCard.objects.get(pk=r.json()["data"]["id"])
    assert (card.status, card.is_default, card.created_by) == ("DRAFT", False, admin)
    assert AuditLog.objects.filter(
        action="RATE_CARD_CREATED", entity_id=card.id, user=admin
    ).exists()


def test_creation_refuse_une_fin_avant_le_debut(admin):
    r = client_for(admin).post(
        "/api/rate-cards", {"name": "X", "validFrom": "2027-01-01", "validTo": "2026-12-31"}
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_creation_reservee_aux_admins(admin):
    r = client_for(create_user(Role.COMMERCIAL)).post(
        "/api/rate-cards", {"name": "X", "validFrom": "2027-01-01"}
    )
    assert r.status_code == 403


# ── lignes (brouillon uniquement) ────────────────────────────────────────────
def test_ajout_modification_suppression_de_ligne(admin):
    card = create_rate_card(admin, status="DRAFT")
    fmt = create_format()
    c = client_for(admin)

    r = c.post(f"/api/admin/rate-cards/{card.id}/lines", line_payload(fmt))
    assert r.status_code == 201
    dto = r.json()["data"]
    assert dto["currency"] == "FCFA" and dto["grossPrice"] == 450000

    r = c.patch(f"/api/admin/rate-cards/{card.id}/lines/{dto['id']}", {"grossPrice": 475000.5})
    assert r.status_code == 200 and r.json()["data"]["grossPrice"] == 475000.5
    assert r.json()["data"]["channel"] == "GTV1"  # PATCH partiel : le reste est conservé

    r = c.delete(f"/api/admin/rate-cards/{card.id}/lines/{dto['id']}")
    assert r.status_code == 204 and r.content == b""
    assert not RateCardLine.objects.filter(pk=dto["id"]).exists()

    actions = set(AuditLog.objects.filter(entity_id=card.id).values_list("action", flat=True))
    assert {"RATE_CARD_LINE_ADDED", "RATE_CARD_LINE_UPDATED", "RATE_CARD_LINE_REMOVED"} <= actions


def test_ligne_en_double_donne_409(admin):
    card, fmt = create_rate_card(admin, status="DRAFT"), create_format()
    c = client_for(admin)
    assert c.post(f"/api/admin/rate-cards/{card.id}/lines", line_payload(fmt)).status_code == 201
    r = c.post(f"/api/admin/rate-cards/{card.id}/lines", line_payload(fmt))
    assert r.status_code == 409 and r.json()["error"]["code"] == "DUPLICATE_RATE_CARD_LINE"
    assert card.lines.count() == 1


def test_grille_non_brouillon_est_immuable(admin):
    ctx = setup_catalog(admin)
    c = client_for(admin)
    base = f"/api/admin/rate-cards/{ctx['card'].id}/lines"
    for r in (
        c.post(base, line_payload(create_format())),
        c.patch(f"{base}/{ctx['line_a'].id}", {"grossPrice": 1}),
        c.delete(f"{base}/{ctx['line_a'].id}"),
    ):
        assert r.status_code == 409 and r.json()["error"]["code"] == "RATE_CARD_NOT_DRAFT"
    ctx["line_a"].refresh_from_db()
    assert ctx["line_a"].gross_price == 500000


@pytest.mark.parametrize(
    "over",
    [
        {"grossPrice": -1},
        {"discountMaxPct": 101},
        {"daypart": "MATIN"},
        {"currency": "EURO"},
        {"channel": ""},
        {"formatId": "00000000-0000-0000-0000-000000000000"},
    ],
)
def test_validation_des_lignes(admin, over):
    card, fmt = create_rate_card(admin, status="DRAFT"), create_format()
    r = client_for(admin).post(f"/api/admin/rate-cards/{card.id}/lines", line_payload(fmt, **over))
    assert r.status_code == 400 and r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_format_inactif_refuse(admin):
    card, fmt = create_rate_card(admin, status="DRAFT"), create_format(is_active=False)
    r = client_for(admin).post(f"/api/admin/rate-cards/{card.id}/lines", line_payload(fmt))
    assert r.status_code == 400


def test_ligne_dune_autre_grille_introuvable(admin):
    card_a, card_b = (
        create_rate_card(admin, status="DRAFT"),
        create_rate_card(admin, status="DRAFT"),
    )
    line = create_line(card_b, create_format())
    r = client_for(admin).delete(f"/api/admin/rate-cards/{card_a.id}/lines/{line.id}")
    assert r.status_code == 404


def test_edition_des_lignes_reservee_aux_admins(admin):
    card = create_rate_card(admin, status="DRAFT")
    r = client_for(create_user(Role.COMMERCIAL)).post(f"/api/admin/rate-cards/{card.id}/lines", {})
    assert r.status_code == 403


# ── activation (J6) ──────────────────────────────────────────────────────────
def test_activation_archive_la_precedente_et_devient_defaut(admin):
    old = setup_catalog(admin)["card"]
    other_active = create_rate_card(admin, status="ACTIVE", is_default=False, name="Autre active")
    draft = create_rate_card(admin, status="DRAFT")
    create_line(draft, create_format())

    r = client_for(admin).patch(f"/api/rate-cards/{draft.id}/activate")
    assert r.status_code == 200
    assert r.json()["data"] == {"id": str(draft.id), "status": "ACTIVE", "isDefault": True}

    for card in (old, other_active, draft):
        card.refresh_from_db()
    assert (draft.status, draft.is_default) == ("ACTIVE", True)
    assert (old.status, old.is_default) == ("ARCHIVED", False)
    assert (other_active.status, other_active.is_default) == ("ACTIVE", False)  # 009 : multi-active
    assert RateCard.objects.filter(is_default=True).count() == 1

    log = AuditLog.objects.get(action="RATE_CARD_ACTIVATED")
    assert log.entity_id == draft.id and log.user == admin
    assert log.after["archived_rate_card_ids"] == [str(old.id)]
    # la nouvelle grille est servie à /rate-cards/active
    assert client_for(admin).get("/api/rate-cards/active").json()["data"]["id"] == str(draft.id)


def test_activation_sans_ligne_refusee(admin):
    draft = create_rate_card(admin, status="DRAFT")
    r = client_for(admin).patch(f"/api/rate-cards/{draft.id}/activate")
    assert r.status_code == 409 and r.json()["error"]["code"] == "RATE_CARD_EMPTY"


def test_activation_dune_grille_deja_active_refusee_et_sans_effet(admin):
    ctx = setup_catalog(admin)
    r = client_for(admin).patch(f"/api/rate-cards/{ctx['card'].id}/activate")
    assert r.status_code == 409 and r.json()["error"]["code"] == "RATE_CARD_NOT_DRAFT"
    assert not AuditLog.objects.filter(action="RATE_CARD_ACTIVATED").exists()


def test_activation_atomique_rien_nest_modifie_en_cas_derreur(admin, monkeypatch):
    """La sauvegarde de la NOUVELLE grille échoue alors que l'ancienne vient d'être archivée :
    la transaction doit annuler l'archivage."""
    old = setup_catalog(admin)["card"]
    draft = create_rate_card(admin, status="DRAFT")
    create_line(draft, create_format())
    real_save = RateCard.save

    def failing_save(self, *args, **kwargs):
        if self.pk == draft.pk:
            raise RuntimeError("panne")
        return real_save(self, *args, **kwargs)

    monkeypatch.setattr(RateCard, "save", failing_save)
    r = client_for(admin).patch(f"/api/rate-cards/{draft.id}/activate")
    monkeypatch.undo()

    assert r.status_code == 500 and r.json()["error"]["code"] == "INTERNAL_ERROR"
    for card in (old, draft):
        card.refresh_from_db()
    assert (old.status, old.is_default) == ("ACTIVE", True)  # archivage annulé
    assert (draft.status, draft.is_default) == ("DRAFT", False)
    assert not AuditLog.objects.filter(action="RATE_CARD_ACTIVATED").exists()


def test_activation_reservee_aux_admins(admin):
    draft = create_rate_card(admin, status="DRAFT")
    r = client_for(create_user(Role.COMMERCIAL)).patch(f"/api/rate-cards/{draft.id}/activate")
    assert r.status_code == 403


def test_id_non_uuid_donne_404_json():
    r = client_for(create_user(Role.ADMIN)).patch("/api/rate-cards/abc/activate")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"


def test_edition_et_suppression_brouillon(admin):
    c = client_for(admin)
    draft = create_rate_card(admin, status="DRAFT", name="Init")
    create_line(draft, create_format())
    r = c.patch(f"/api/rate-cards/{draft.id}", {"name": "Modifiée", "validTo": "2028-12-31"})
    assert r.status_code == 200 and r.json()["data"]["name"] == "Modifiée"
    active = create_rate_card(admin, status="ACTIVE")
    assert c.patch(f"/api/rate-cards/{active.id}", {"name": "Non"}).status_code == 409
    assert c.delete(f"/api/rate-cards/{active.id}").status_code == 409
    assert c.delete(f"/api/rate-cards/{draft.id}").status_code == 204
    assert not RateCard.objects.filter(pk=draft.id).exists()


def test_grille_expiree_refusee_a_l_activation_et_au_defaut(admin):
    from datetime import date, timedelta

    from django.utils import timezone

    yesterday = timezone.localdate() - timedelta(days=1)
    draft = create_rate_card(admin, status="DRAFT", valid_from=date(2020, 1, 1), valid_to=yesterday)
    create_line(draft, create_format())
    c = client_for(admin)
    r = c.patch(f"/api/rate-cards/{draft.id}/activate")
    assert r.status_code == 409 and r.json()["error"]["code"] == "RATE_CARD_EXPIRED"
    expired_active = create_rate_card(
        admin, status="ACTIVE", valid_from=date(2020, 1, 1), valid_to=yesterday
    )
    assert expired_active.is_default is True
    assert c.get("/api/rate-cards/active").status_code == 404


# ── duplication ──────────────────────────────────────────────────────────────
def test_duplication_cree_un_brouillon_modifiable_sans_toucher_l_original(admin):
    ctx = setup_catalog(admin)
    c = client_for(admin)
    r = c.post(f"/api/rate-cards/{ctx['card'].id}/duplicate")
    assert r.status_code == 201, r.content
    copy = RateCard.objects.get(pk=r.json()["data"]["id"])
    assert copy.status == "DRAFT" and not copy.is_default and copy.name == "Grille 2026 (copie)"
    prices = sorted(
        copy.lines.values_list(
            "channel", "daypart", "gross_price", "discount_max_pct", "is_negotiable"
        )
    )
    assert prices == sorted(
        ctx["card"].lines.values_list(
            "channel", "daypart", "gross_price", "discount_max_pct", "is_negotiable"
        )
    )
    assert AuditLog.objects.filter(action="RATE_CARD_DUPLICATED", entity_id=copy.id).exists()

    # Le brouillon se modifie et s'active ; l'original est archivé, ses prix intacts.
    line = copy.lines.get(format=ctx["fmt_a"])
    assert (
        c.patch(
            f"/api/admin/rate-cards/{copy.id}/lines/{line.id}", {"grossPrice": 650000}
        ).status_code
        == 200
    )
    assert c.patch(f"/api/rate-cards/{copy.id}/activate").status_code == 200
    ctx["card"].refresh_from_db()
    ctx["line_a"].refresh_from_db()
    assert ctx["card"].status == "ARCHIVED" and ctx["line_a"].gross_price == 500000


def test_duplication_reservee_aux_admins(admin):
    ctx = setup_catalog(admin)
    r = client_for(create_user(Role.COMMERCIAL)).post(f"/api/rate-cards/{ctx['card'].id}/duplicate")
    assert r.status_code == 403
    assert RateCard.objects.count() == 1
