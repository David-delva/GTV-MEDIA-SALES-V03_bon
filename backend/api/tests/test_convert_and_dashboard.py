"""Conversion d'une demande visiteur en projet (R1) et tableau de bord commercial (R7)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from accounts.models import Role
from billing.models import Invoice
from billing.tests.helpers import EXPECTED_TTC, make_invoice, make_quote, sales_context
from core.tests.factories import client_for, create_client, create_user, setup_catalog
from crm.models import Advertiser, Client, Contact
from projects.models import Project
from quotes.models import QuoteRequest

pytestmark = pytest.mark.django_db


def _visitor_request(cat, company="Hôtel Okoumé", email="direction@okoume.ga"):
    adv = Advertiser.objects.create(company_name=company, city="Port-Gentil", tax_id="NIF-OK")
    contact = Contact.objects.create(advertiser=adv, full_name="M. Nzé", email=email, phone="+241 077")
    return QuoteRequest.objects.create(
        reference="DEM-2026-0042", advertiser=adv, contact=contact, objective="NOTORIETE",
        status=QuoteRequest.Status.SOUMISE, submitted_at=timezone.now(),
        campaign_brief={"objective": "NOTORIETE", "budget_ht": "3000000", "period_start": "2026-12-01",
                        "period_end": "2026-12-31"},
        plan_snapshot={"plan": [
            {"format_id": str(cat["fmt_a"].id), "daypart": "PRIME", "channel": "GTV1", "quantity": 3},
            {"format_id": "00000000-0000-0000-0000-000000000000", "daypart": "PRIME", "channel": "GTV1", "quantity": 1},
        ]},
    )


def test_conversion_cree_client_projet_et_plan():
    admin = create_user(Role.ADMIN)
    seller = create_user(Role.COMMERCIAL)
    cat = setup_catalog(admin)
    qr = _visitor_request(cat)
    r = client_for(seller).post(f"/api/visitor/quote-requests/{qr.reference}/convert", {})
    assert r.status_code == 201, r.content
    body = r.json()["data"]
    assert body["skippedLines"] == 1
    project = Project.objects.get(pk=body["projectId"])
    assert project.owner == seller and project.budget_target == Decimal("3000000")
    assert project.campaign_start.isoformat() == "2026-12-01"
    client = Client.objects.get(pk=body["clientId"])
    assert client.name == "Hôtel Okoumé" and client.email == "direction@okoume.ga" and client.tax_id == "NIF-OK"
    sim = project.simulations.get()
    assert sim.inputs["lines"][0]["quantity"] == 3
    qr.refresh_from_db()
    assert qr.project == project and qr.status == QuoteRequest.Status.EN_QUALIFICATION
    assert qr.advertiser.client == client
    r = client_for(seller).post(f"/api/visitor/quote-requests/{qr.reference}/convert", {})
    assert r.status_code == 409 and r.json()["error"]["code"] == "ALREADY_CONVERTED"


def test_conversion_rattache_un_client_existant_de_meme_nom():
    admin = create_user(Role.ADMIN)
    cat = setup_catalog(admin)
    existing = create_client("HÔTEL OKOUMÉ".title())
    qr = _visitor_request(cat, company="hôtel okoumé")
    r = client_for(admin).post(f"/api/visitor/quote-requests/{qr.reference}/convert", {})
    assert r.json()["data"]["clientId"] == str(existing.id)
    assert Client.objects.count() == 1


def test_conversion_reservee_aux_vendeurs():
    admin = create_user(Role.ADMIN)
    qr = _visitor_request(setup_catalog(admin))
    viewer = client_for(create_user(Role.VIEWER))
    assert viewer.post(f"/api/visitor/quote-requests/{qr.reference}/convert", {}).status_code == 403


# ── tableau de bord ──────────────────────────────────────────────────────────
def test_tableau_de_bord_chiffres_cles():
    ctx = sales_context()
    inv = make_invoice(ctx)
    client_for(ctx["admin"]).post(f"/api/invoices/{inv['id']}/payments",
                    {"amount": 832000, "paidOn": timezone.localdate().isoformat(), "method": "AIRTEL_MONEY",
                     "transactionRef": "AM-1"})
    data = client_for(ctx["admin"]).get("/api/dashboard?period=30d").json()["data"]
    k = data["kpis"]
    assert Decimal(str(k["invoiced"])) == EXPECTED_TTC
    assert Decimal(str(k["collected"])) == Decimal("832000")
    assert Decimal(str(k["outstanding"])) == Decimal("2000000")
    assert k["quotesAccepted"] == 1 and k["conversionRate"] == 100.0
    assert len(data["monthly"]) == 12
    assert Decimal(str(data["monthly"][-1]["invoiced"])) == EXPECTED_TTC
    assert data["paymentMethods"][0]["label"] == "Airtel Money"
    assert data["topClients"][0]["name"] == "Banque Atlantique"
    assert {f["label"] for f in data["byFormat"]} == {"Spot 30 s", "Parrainage JT"}
    assert data["byCommercial"][0]["won"] == 1
    assert sum(Decimal(str(a["amount"])) for a in data["aging"]) == Decimal("2000000")
    assert {a["label"] for a in data["recentActivity"]} >= {"Facture émise", "Paiement encaissé"}


def test_tableau_de_bord_retards_et_perimetre_commercial():
    ctx = sales_context()
    inv = make_invoice(ctx)
    Invoice.objects.filter(pk=inv["id"]).update(
        issue_date=timezone.localdate() - timedelta(days=70), due_date=timezone.localdate() - timedelta(days=40))
    data = ctx["api"].get("/api/dashboard").json()["data"]
    assert data["scope"]["isPersonal"] is True and data["byCommercial"] == []
    assert data["kpis"]["overdueCount"] == 1
    assert data["overdueInvoices"][0]["daysOverdue"] == 40
    assert next(a for a in data["aging"] if a["bucket"] == "d60")["amount"] == float(EXPECTED_TTC)
    other = client_for(create_user(Role.COMMERCIAL)).get("/api/dashboard").json()["data"]
    assert other["kpis"]["outstanding"] == 0 and other["overdueInvoices"] == []


def test_tableau_de_bord_devis_en_attente_et_expirant():
    ctx = sales_context()
    make_quote(ctx)
    data = ctx["api"].get("/api/dashboard?period=ytd").json()["data"]
    assert data["kpis"]["pipelineCount"] == 1
    assert data["period"]["key"] == "ytd"
    assert data["expiringQuotes"] == []  # valable 30 jours


def test_vide_sans_erreur():
    data = client_for(create_user(Role.VIEWER)).get("/api/dashboard?period=n_importe_quoi").json()["data"]
    assert data["period"]["key"] == "12m" and data["kpis"]["invoiced"] == 0
    assert data["kpis"]["conversionRate"] is None


def test_demande_transformee_en_devis():
    admin = create_user(Role.ADMIN)
    seller = create_user(Role.COMMERCIAL)
    cat = setup_catalog(admin)
    qr = _visitor_request(cat)
    api = client_for(seller)
    r = api.post(f"/api/visitor/quote-requests/{qr.reference}/quote", {})
    assert r.status_code == 201, r.content
    body = r.json()["data"]
    quote = api.get(f"/api/quotes/{body['quoteId']}").json()["data"]
    assert quote["status"] == "DRAFT" and len(quote["lines"]) == 1 and quote["lines"][0]["quantity"] == 3
    qr.refresh_from_db()
    assert qr.status == QuoteRequest.Status.DEVIS_EN_PREPARATION
    assert body["quoteId"] in [q["id"] for q in api.get("/api/quotes").json()["data"]]
    # supprimer le devis rouvre la demande à la qualification
    assert api.delete(f"/api/quotes/{body['quoteId']}").status_code == 204
    qr.refresh_from_db()
    assert qr.status == QuoteRequest.Status.EN_QUALIFICATION


def test_dashboard_regroupement_des_ventes():
    ctx = sales_context()
    make_invoice(ctx)
    for group, size in (("day", 30), ("week", 12), ("month", 12), ("year", 5)):
        data = ctx["api"].get(f"/api/dashboard?group={group}").json()["data"]
        assert data["salesSeries"]["group"] == group and len(data["salesSeries"]["points"]) == size
        assert sum(Decimal(str(p["invoiced"])) for p in data["salesSeries"]["points"]) == EXPECTED_TTC
    data = ctx["api"].get("/api/dashboard?group=bidon").json()["data"]
    assert data["salesSeries"]["group"] == "month"
    assert [s["key"] for s in data["pipelineFunnel"]] == ["requests", "quotes", "accepted", "invoiced", "paid"]
