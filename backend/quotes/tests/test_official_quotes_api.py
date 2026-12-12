"""Devis officiels (R2) : génération, brouillon, envoi, décision, expiration, versions, PDF."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from accounts.models import Role
from billing.tests.helpers import EXPECTED_HT, EXPECTED_TTC, EXPECTED_TVA, make_quote, sales_context
from core.models import AuditLog
from core.tests.factories import client_for, create_user
from projects.models import Project
from quotes.models import Quote

pytestmark = pytest.mark.django_db


@pytest.fixture
def ctx():
    return sales_context()


def test_generation_depuis_le_plan_enregistre(ctx):
    quote = make_quote(ctx, send=False)
    assert quote["status"] == "DRAFT" and quote["version"] == 1
    assert quote["reference"].startswith("DEV-")
    assert Decimal(str(quote["totalHt"])) == EXPECTED_HT
    assert Decimal(str(quote["totalTva"])) == EXPECTED_TVA
    assert Decimal(str(quote["totalTtc"])) == EXPECTED_TTC
    assert [ln["quantity"] for ln in quote["lines"]] == [4, 2]
    assert AuditLog.objects.filter(action="QUOTE_CREATED").exists()


def test_projet_brouillon_refuse(ctx):
    ctx["project"].status = "DRAFT"
    ctx["project"].save()
    r = ctx["api"].post(f"/api/projects/{ctx['project'].id}/quotes", {})
    assert r.status_code == 409 and r.json()["error"]["code"] == "PROJECT_NOT_SUBMITTED"


def test_modifier_un_brouillon_recalcule_et_plafonne(ctx):
    quote = make_quote(ctx, send=False)
    first, second = quote["lines"]
    api = ctx["api"]
    r = api.patch(
        f"/api/quotes/{quote['id']}",
        {"lines": [{"id": first["id"], "quantity": 2, "discountPct": 50}]},
    )
    assert r.status_code == 400 and r.json()["error"]["code"] == "DISCOUNT_EXCEEDED"
    r = api.patch(
        f"/api/quotes/{quote['id']}",
        {
            "conditions": "Paiement à 30 jours",
            "validityDays": 15,
            "lines": [{"id": first["id"], "quantity": 2, "discountPct": 15}],
        },
    )
    assert r.status_code == 200, r.content
    body = r.json()["data"]
    assert len(body["lines"]) == 1  # la ligne omise est retirée
    assert Decimal(str(body["totalHt"])) == Decimal("850000.00")  # 2 × 500 000 × 0,85
    assert body["validityDays"] == 15 and body["conditions"] == "Paiement à 30 jours"


def test_envoi_fixe_la_validite_passe_en_negociation_et_envoie_le_pdf(
    ctx, mailoutbox, django_capture_on_commit_callbacks
):
    quote = make_quote(ctx, send=False)
    with django_capture_on_commit_callbacks(execute=True):
        r = ctx["api"].post(f"/api/quotes/{quote['id']}/send", {})
    assert r.status_code == 200, r.content
    body = r.json()["data"]
    assert body["status"] == "SENT" and body["emailSent"] is True
    assert body["validUntil"] == (timezone.localdate() + timedelta(days=30)).isoformat()
    ctx["project"].refresh_from_db()
    assert ctx["project"].status == Project.Status.NEGOTIATION
    assert len(mailoutbox) == 1
    mail = mailoutbox[0]
    assert mail.to == ["compta@banque.ga"] and quote["reference"] in mail.subject
    name, content, mime = mail.attachments[0]
    assert (
        name == f"{quote['reference']}.pdf" and mime == "application/pdf" and content[:4] == b"%PDF"
    )
    # un devis envoyé reste modifiable : il repasse en brouillon, à renvoyer au client
    r = ctx["api"].patch(f"/api/quotes/{quote['id']}", {"validityDays": 10})
    assert r.status_code == 200 and r.json()["data"]["status"] == "DRAFT"


def test_acceptation_gagne_le_projet(ctx):
    quote = make_quote(ctx, accept=True)
    assert quote["status"] == "ACCEPTED" and quote["decidedVia"] == "STAFF"
    ctx["project"].refresh_from_db()
    assert ctx["project"].status == Project.Status.CLOSED_WON
    r = ctx["api"].post(f"/api/quotes/{quote['id']}/decision", {"decision": "REFUSE"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "QUOTE_NOT_PENDING"


def test_refus_puis_nouvelle_version_rouvre_le_projet(ctx):
    quote = make_quote(ctx)
    r = ctx["api"].post(
        f"/api/quotes/{quote['id']}/decision", {"decision": "REFUSE", "reason": "Trop cher"}
    )
    assert r.status_code == 200 and r.json()["data"]["decisionReason"] == "Trop cher"
    ctx["project"].refresh_from_db()
    assert ctx["project"].status == Project.Status.CLOSED_LOST
    v2 = make_quote(ctx, send=False)
    assert v2["version"] == 2
    ctx["project"].refresh_from_db()
    assert ctx["project"].status == Project.Status.NEGOTIATION


def test_nouvelle_version_remplace_le_devis_envoye(ctx):
    v1 = make_quote(ctx)
    make_quote(ctx, send=False)
    assert Quote.objects.get(pk=v1["id"]).status == Quote.Status.REPLACED


def test_devis_expire_ne_peut_plus_etre_accepte(ctx):
    quote = make_quote(ctx)
    Quote.objects.filter(pk=quote["id"]).update(
        valid_until=timezone.localdate() - timedelta(days=1)
    )
    r = ctx["api"].post(f"/api/quotes/{quote['id']}/decision", {"decision": "ACCEPT"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "QUOTE_EXPIRED"
    assert ctx["api"].get(f"/api/quotes/{quote['id']}").json()["data"]["status"] == "EXPIRED"


def test_un_autre_commercial_ne_voit_pas_le_devis(ctx):
    quote = make_quote(ctx)
    other = client_for(create_user(Role.COMMERCIAL))
    assert other.get(f"/api/quotes/{quote['id']}").status_code == 404
    assert other.get("/api/quotes").json()["data"] == []
    assert client_for(ctx["admin"]).get("/api/quotes").json()["data"][0]["id"] == quote["id"]


def test_pdf_du_devis(ctx):
    quote = make_quote(ctx)
    r = ctx["api"].get(f"/api/quotes/{quote['id']}/pdf")
    assert r.status_code == 200 and r["Content-Type"] == "application/pdf"
    assert r.content[:4] == b"%PDF"


def test_lecteur_ne_peut_pas_generer(ctx):
    viewer = client_for(create_user(Role.DG))
    assert viewer.post(f"/api/projects/{ctx['project'].id}/quotes", {}).status_code == 403


def test_devis_accepte_quitte_le_tableau_des_devis_et_devient_commande(ctx):
    quote = make_quote(ctx, accept=True)
    ids = [q["id"] for q in ctx["api"].get("/api/quotes").json()["data"]]
    assert quote["id"] not in ids
    project = next(
        p
        for p in ctx["api"].get("/api/projects").json()["data"]
        if p["id"] == str(ctx["project"].id)
    )
    assert project["order"]["quoteId"] == quote["id"] and project["order"]["invoice"] is None


def test_supprimer_un_devis_non_accepte(ctx):
    quote = make_quote(ctx, send=False)
    r = ctx["api"].delete(f"/api/quotes/{quote['id']}")
    assert r.status_code == 204
    assert not Quote.objects.filter(pk=quote["id"]).exists()
    assert AuditLog.objects.filter(action="QUOTE_DELETED").exists()


def test_devis_accepte_ne_se_supprime_pas(ctx):
    quote = make_quote(ctx, accept=True)
    r = ctx["api"].delete(f"/api/quotes/{quote['id']}")
    assert r.status_code == 409 and r.json()["error"]["code"] == "QUOTE_LOCKED"


def test_version_remplacee_ne_se_supprime_pas(ctx):
    old = make_quote(ctx, send=False)
    assert ctx["api"].post(f"/api/projects/{ctx['project'].id}/quotes", {}).status_code == 201
    r = ctx["api"].delete(f"/api/quotes/{old['id']}")
    assert r.status_code == 409 and r.json()["error"]["code"] == "QUOTE_LOCKED"
    assert Quote.objects.filter(pk=old["id"], status=Quote.Status.REPLACED).exists()


def test_modifier_un_devis_envoye_le_repasse_en_brouillon(ctx):
    quote = make_quote(ctx, send=True)
    line = quote["lines"][0]
    r = ctx["api"].patch(
        f"/api/quotes/{quote['id']}",
        {"lines": [{"id": line["id"], "quantity": 1, "discountPct": 0}]},
    )
    assert r.status_code == 200, r.content
    body = r.json()["data"]
    assert body["status"] == "DRAFT" and body["sentAt"] is None and body["validUntil"] is None
