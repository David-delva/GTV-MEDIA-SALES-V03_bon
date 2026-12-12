"""Factures, avoirs, paiements, reçus (R3, R4)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied
from django.utils import timezone

from accounts.models import Role
from billing.models import Invoice, Payment
from billing.serializers import PortalInvoiceSerializer
from billing.tests.helpers import EXPECTED_TTC, make_invoice, make_quote, sales_context
from billing.words import amount_to_words, number_to_words
from core.tests.factories import client_for, create_user

pytestmark = pytest.mark.django_db


@pytest.fixture
def ctx():
    return sales_context()


def _pay(ctx, invoice_id, amount, **extra):
    data = {"amount": amount, "paidOn": timezone.localdate().isoformat(), "method": "CASH", **extra}
    return client_for(ctx["admin"]).post(f"/api/invoices/{invoice_id}/payments", data)


# ── montant en lettres ───────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("n", "words"),
    [
        (0, "zéro"),
        (21, "vingt et un"),
        (71, "soixante et onze"),
        (80, "quatre-vingts"),
        (81, "quatre-vingt-un"),
        (99, "quatre-vingt-dix-neuf"),
        (200, "deux cents"),
        (201, "deux cent un"),
        (1000, "mille"),
        (80000, "quatre-vingt mille"),
        (200000, "deux cent mille"),
        (1_000_000, "un million"),
        (2_832_000, "deux millions huit cent trente-deux mille"),
        (80_000_000, "quatre-vingts millions"),
    ],
)
def test_nombres_en_lettres(n, words):
    assert number_to_words(n) == words


def test_montant_en_lettres():
    assert (
        amount_to_words(Decimal("2832000"))
        == "Deux millions huit cent trente-deux mille francs CFA"
    )
    assert amount_to_words(Decimal("1000000")) == "Un million de francs CFA"
    assert amount_to_words(Decimal("1.50")) == "Un franc CFA et cinquante centimes"


# ── facture ──────────────────────────────────────────────────────────────────
def test_facture_d_un_devis_accepte(ctx, mailoutbox, django_capture_on_commit_callbacks):
    quote = make_quote(ctx, accept=True)
    with django_capture_on_commit_callbacks(execute=True):
        r = ctx["api"].post(f"/api/quotes/{quote['id']}/invoice", {})
    assert r.status_code == 201, r.content
    inv = r.json()["data"]
    assert inv["reference"].startswith("FAC-") and inv["status"] == "ISSUED"
    assert (
        Decimal(str(inv["totalTtc"])) == EXPECTED_TTC
        and Decimal(str(inv["balanceDue"])) == EXPECTED_TTC
    )
    assert inv["dueDate"] == (timezone.localdate() + timedelta(days=30)).isoformat()
    assert inv["billingSnapshot"]["taxId"] == "NIF-123"
    assert len(inv["lines"]) == 2
    assert inv["sentAt"] is None and not mailoutbox  # l'envoi au client est une action explicite
    with django_capture_on_commit_callbacks(execute=True):
        sent = ctx["api"].post(f"/api/invoices/{inv['id']}/send", {})
    assert sent.status_code == 200, sent.content
    assert sent.json()["data"]["sentAt"] and sent.json()["data"]["emailSent"] is True
    assert mailoutbox and mailoutbox[-1].attachments[0][0] == f"{inv['reference']}.pdf"
    # une seule facture en cours par devis
    r = ctx["api"].post(f"/api/quotes/{quote['id']}/invoice", {})
    assert r.status_code == 409 and r.json()["error"]["code"] == "INVOICE_EXISTS"


def test_devis_non_accepte_ne_se_facture_pas(ctx):
    quote = make_quote(ctx)
    r = ctx["api"].post(f"/api/quotes/{quote['id']}/invoice", {})
    assert r.status_code == 409 and r.json()["error"]["code"] == "QUOTE_NOT_ACCEPTED"


def test_fiche_client_incomplete(ctx):
    ctx["client"].address = None
    ctx["client"].save()
    quote = make_quote(ctx, accept=True)
    r = ctx["api"].post(f"/api/quotes/{quote['id']}/invoice", {})
    assert r.status_code == 400 and r.json()["error"]["code"] == "BILLING_INFO_MISSING"
    assert "adresse" in r.json()["error"]["message"]


def test_facture_inalterable(ctx):
    inv = Invoice.objects.get(pk=make_invoice(ctx)["id"])
    inv.total_ttc = Decimal("1")
    with pytest.raises(PermissionDenied):
        inv.save()
    with pytest.raises(PermissionDenied):
        inv.delete()
    with pytest.raises(PermissionDenied):
        Invoice.objects.all().delete()


def test_coordonnees_figees_a_l_emission(ctx):
    inv = make_invoice(ctx)
    ctx["client"].address = "Nouvelle adresse"
    ctx["client"].save()
    body = ctx["api"].get(f"/api/invoices/{inv['id']}").json()["data"]
    assert body["billingSnapshot"]["address"] == "Bd Triomphal"


# ── paiements ────────────────────────────────────────────────────────────────
def test_paiements_partiels_puis_solde(ctx, mailoutbox, django_capture_on_commit_callbacks):
    inv = make_invoice(ctx)
    with django_capture_on_commit_callbacks(execute=True):
        r = _pay(ctx, inv["id"], 1000000, method="TRANSFER", transactionRef="VIR-001")
    assert r.status_code == 201, r.content
    payment = r.json()["data"]
    assert payment["reference"].startswith("REC-") and payment["methodLabel"] == "Virement bancaire"
    assert mailoutbox[-1].attachments[0][0] == f"{payment['reference']}.pdf"
    body = ctx["api"].get(f"/api/invoices/{inv['id']}").json()["data"]
    assert body["status"] == "PARTIALLY_PAID" and Decimal(str(body["balanceDue"])) == Decimal(
        "1832000.00"
    )
    r = _pay(ctx, inv["id"], 2000000)
    assert r.status_code == 400 and r.json()["error"]["code"] == "AMOUNT_EXCEEDS_BALANCE"
    assert _pay(ctx, inv["id"], 1832000).status_code == 201
    body = ctx["api"].get(f"/api/invoices/{inv['id']}").json()["data"]
    assert body["status"] == "PAID" and body["balanceDue"] == 0
    assert _pay(ctx, inv["id"], 1).json()["error"]["code"] == "INVOICE_ALREADY_PAID"


def test_reference_obligatoire_pour_un_virement(ctx):
    inv = make_invoice(ctx)
    r = _pay(ctx, inv["id"], 1000, method="TRANSFER")
    assert r.status_code == 400 and r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_paiement_dans_le_futur_refuse(ctx):
    inv = make_invoice(ctx)
    r = _pay(ctx, inv["id"], 1000, paidOn=(timezone.localdate() + timedelta(days=2)).isoformat())
    assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_DATE"


def test_recu_pdf_et_annulation_par_admin(ctx):
    inv = make_invoice(ctx)
    payment = _pay(ctx, inv["id"], 500000).json()["data"]
    r = ctx["api"].get(f"/api/payments/{payment['id']}/receipt")
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    assert (
        ctx["api"].post(f"/api/payments/{payment['id']}/cancel", {"reason": "Erreur"}).status_code
        == 403
    )
    admin = client_for(ctx["admin"])
    r = admin.post(f"/api/payments/{payment['id']}/cancel", {"reason": "Chèque rejeté"})
    assert r.status_code == 200 and r.json()["data"]["cancelReason"] == "Chèque rejeté"
    body = admin.get(f"/api/invoices/{inv['id']}").json()["data"]
    assert body["status"] == "ISSUED" and body["amountPaid"] == 0
    assert Payment.objects.filter(pk=payment["id"]).exists()  # jamais supprimé


# ── avoir ────────────────────────────────────────────────────────────────────
def test_avoir_annule_la_facture_et_permet_de_refacturer(ctx):
    inv = make_invoice(ctx)
    admin = client_for(ctx["admin"])
    r = admin.post(f"/api/invoices/{inv['id']}/credit-note", {"reason": "Erreur de remise"})
    assert r.status_code == 201, r.content
    credit = r.json()["data"]
    assert credit["kind"] == "CREDIT_NOTE" and credit["reference"].startswith("AV-")
    assert Decimal(str(credit["totalTtc"])) == -EXPECTED_TTC
    assert credit["originalInvoiceReference"] == inv["reference"]
    assert admin.get(f"/api/invoices/{inv['id']}").json()["data"]["status"] == "CANCELLED"
    r = admin.post(f"/api/quotes/{inv['quoteId']}/invoice", {})
    assert r.status_code == 201 and r.json()["data"]["reference"] != inv["reference"]


def test_avoir_solde_la_facture_annulee_et_peut_etre_renvoye(ctx):
    inv = make_invoice(ctx)
    admin = client_for(ctx["admin"])
    credit = admin.post(
        f"/api/invoices/{inv['id']}/credit-note", {"reason": "Erreur de remise"}
    ).json()["data"]
    assert credit["balanceDue"] == 0 and credit["sentAt"]
    original = admin.get(f"/api/invoices/{inv['id']}").json()["data"]
    assert original["balanceDue"] == 0
    r = admin.post(f"/api/invoices/{credit['id']}/send", {})
    assert r.status_code == 200 and r.json()["data"]["emailSent"] is True
    r = admin.post(f"/api/invoices/{inv['id']}/send", {})
    assert r.status_code == 409
    stored = Invoice.objects.get(pk=credit["id"])
    assert PortalInvoiceSerializer(stored).data["credit_reason"] == "Erreur de remise"
    assert PortalInvoiceSerializer(Invoice.objects.get(pk=inv["id"])).data["credit_reason"] is None


def test_avoir_total_sur_facture_payee_sans_annuler_le_paiement(ctx):
    inv = make_invoice(ctx)
    _pay(ctx, inv["id"], EXPECTED_TTC)
    admin = client_for(ctx["admin"])
    r = admin.post(f"/api/invoices/{inv['id']}/credit-note", {"reason": "Geste commercial"})
    assert r.status_code == 201, r.content
    credit = r.json()["data"]
    assert Decimal(str(credit["totalTtc"])) == -EXPECTED_TTC
    original = admin.get(f"/api/invoices/{inv['id']}").json()["data"]
    assert original["status"] == "CANCELLED" and original["balanceDue"] == 0
    # Le paiement encaissé reste une pièce valide : il n'est pas annulé par l'avoir.
    assert original["payments"][0]["status"] == "CONFIRMED"


def test_avoir_partiel_reduit_le_reste_du(ctx):
    inv = make_invoice(ctx)
    admin = client_for(ctx["admin"])
    r = admin.post(
        f"/api/invoices/{inv['id']}/credit-note",
        {"reason": "Remise commerciale", "amountTtc": 832000},
    )
    assert r.status_code == 201, r.content
    credit = r.json()["data"]
    assert Decimal(str(credit["totalTtc"])) == Decimal("-832000.00")
    original = admin.get(f"/api/invoices/{inv['id']}").json()["data"]
    assert original["status"] == "ISSUED"
    assert Decimal(str(original["balanceDue"])) == Decimal("2000000.00")
    # Un second avoir ne peut pas dépasser le solde créditable.
    too_much = admin.post(
        f"/api/invoices/{inv['id']}/credit-note", {"reason": "Trop", "amountTtc": 2000001}
    )
    assert (
        too_much.status_code == 400 and too_much.json()["error"]["code"] == "AMOUNT_EXCEEDS_INVOICE"
    )


def test_numerotation_continue(ctx):
    first = make_invoice(ctx)
    year = timezone.localdate().year
    assert first["reference"] == f"FAC-{year}-0001"


def test_filtres_impayees_et_en_retard(ctx):
    inv = make_invoice(ctx)
    api = ctx["api"]
    assert [i["id"] for i in api.get("/api/invoices?unpaid=1").json()["data"]] == [inv["id"]]
    assert api.get("/api/invoices?overdue=1").json()["data"] == []
    Invoice.objects.filter(pk=inv["id"]).update(
        issue_date=timezone.localdate() - timedelta(days=60),
        due_date=timezone.localdate() - timedelta(days=30),
    )
    overdue = api.get("/api/invoices?overdue=1").json()["data"]
    assert overdue[0]["daysOverdue"] == 30 and overdue[0]["isOverdue"] is True


def test_un_autre_commercial_ne_voit_pas_la_facture(ctx):
    inv = make_invoice(ctx)
    other = client_for(create_user(Role.COMMERCIAL))
    assert other.get(f"/api/invoices/{inv['id']}").status_code == 404
    assert (
        other.post(
            f"/api/invoices/{inv['id']}/payments",
            {"amount": 1, "paidOn": "2026-01-01", "method": "CASH"},
        ).status_code
        == 403
    )  # saisie réservée à l'admin


def test_parametres_de_facturation(ctx):
    admin = client_for(ctx["admin"])
    current = admin.get("/api/admin/billing-settings").json()["data"]
    assert current["tvaRate"] == 18
    current["paymentTermsDays"] = 45
    current["companyInfo"]["taxId"] = "GTV-NIF"
    r = admin.put("/api/admin/billing-settings", current, format="json")
    assert r.status_code == 200, r.content
    assert r.json()["data"]["paymentTermsDays"] == 45
    inv = make_invoice(ctx)
    assert inv["dueDate"] == (timezone.localdate() + timedelta(days=45)).isoformat()
    assert inv["sellerSnapshot"]["taxId"] == "GTV-NIF"
