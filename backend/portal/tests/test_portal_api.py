"""Espace client (R5, R6) : connexion par lien, isolation des données, décision, messagerie."""

import re
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from billing.tests.helpers import make_invoice, make_quote, sales_context
from core.models import AuditLog
from core.tests.factories import client_for, create_client
from crm.models import Advertiser, Contact
from portal.auth import SESSION_EXPIRES
from projects.models import Project
from quotes.models import Message, TrackingToken

pytestmark = pytest.mark.django_db

LINK = re.compile(r"/espace-client/connexion/([A-Za-z0-9_\-]+)")


@pytest.fixture
def ctx():
    return sales_context()


def _login_link(email, mailoutbox, capture) -> str:
    with capture(execute=True):
        r = APIClient().post("/api/portal/login-request", {"email": email}, format="json")
    assert r.status_code == 202
    return LINK.search(mailoutbox[-1].body).group(1)


def _portal(ctx, mailoutbox, capture, email="compta@banque.ga") -> APIClient:
    token = _login_link(email, mailoutbox, capture)
    api = APIClient()
    r = api.post("/api/portal/login", {"token": token}, format="json")
    assert r.status_code == 200, r.content
    return api


def test_lien_de_connexion_et_session(ctx, mailoutbox, django_capture_on_commit_callbacks):
    api = _portal(ctx, mailoutbox, django_capture_on_commit_callbacks)
    me = api.get("/api/portal/me").json()["data"]
    assert me["client"]["name"] == "Banque Atlantique"
    assert set(me["summary"]) >= {"quotesPending", "invoicesUnpaid", "balanceDue", "unreadMessages"}
    assert AuditLog.objects.filter(action="PORTAL_LOGIN").exists()
    assert api.post("/api/portal/logout").status_code == 204
    assert api.get("/api/portal/me").status_code == 401


def test_adresse_inconnue_meme_reponse_sans_e_mail(ctx, mailoutbox, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        r = APIClient().post("/api/portal/login-request", {"email": "inconnu@exemple.ga"}, format="json")
    assert r.status_code == 202 and mailoutbox == []


def test_lien_a_usage_unique_et_expirant(ctx, mailoutbox, django_capture_on_commit_callbacks):
    token = _login_link("compta@banque.ga", mailoutbox, django_capture_on_commit_callbacks)
    assert APIClient().post("/api/portal/login", {"token": token}, format="json").status_code == 200
    r = APIClient().post("/api/portal/login", {"token": token}, format="json")
    assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_LINK"
    token2 = _login_link("compta@banque.ga", mailoutbox, django_capture_on_commit_callbacks)
    TrackingToken.objects.filter(subject_type="portal_client", revoked_at__isnull=True).update(
        expires_at=timezone.now() - timedelta(seconds=1))
    assert APIClient().post("/api/portal/login", {"token": token2}, format="json").status_code == 400


def test_session_client_expiree(ctx, mailoutbox, django_capture_on_commit_callbacks):
    api = _portal(ctx, mailoutbox, django_capture_on_commit_callbacks)
    session = api.session
    session[SESSION_EXPIRES] = (timezone.now() - timedelta(minutes=1)).isoformat()
    session.save()
    assert api.get("/api/portal/me").status_code == 401


def test_contact_d_un_annonceur_rattache_peut_se_connecter(ctx, mailoutbox, django_capture_on_commit_callbacks):
    adv = Advertiser.objects.create(company_name="Banque Atlantique", client=ctx["client"])
    Contact.objects.create(advertiser=adv, full_name="Awa", email="awa@banque.ga")
    api = _portal(ctx, mailoutbox, django_capture_on_commit_callbacks, email="awa@banque.ga")
    assert api.get("/api/portal/me").json()["data"]["client"]["id"] == str(ctx["client"].id)


def test_une_session_gtv_n_ouvre_pas_l_espace_client(ctx):
    assert ctx["api"].get("/api/portal/me").status_code == 401


def test_isolation_entre_entreprises(ctx, mailoutbox, django_capture_on_commit_callbacks):
    quote = make_quote(ctx)
    invoice_ctx_quote = quote
    other = create_client("Concurrent", email="contact@concurrent.ga")
    api = _portal(ctx, mailoutbox, django_capture_on_commit_callbacks, email="contact@concurrent.ga")
    assert api.get("/api/portal/me").json()["data"]["client"]["id"] == str(other.id)
    assert api.get("/api/portal/quotes").json()["data"] == []
    assert api.get(f"/api/portal/quotes/{invoice_ctx_quote['id']}").status_code == 404
    assert api.get(f"/api/portal/quotes/{quote['id']}/pdf").status_code == 404
    r = api.post(f"/api/portal/quotes/{quote['id']}/decision", {"decision": "ACCEPT"}, format="json")
    assert r.status_code == 404


def test_brouillon_invisible_puis_acceptation_en_ligne(ctx, mailoutbox, django_capture_on_commit_callbacks):
    draft = make_quote(ctx, send=False)
    api = _portal(ctx, mailoutbox, django_capture_on_commit_callbacks)
    assert api.get("/api/portal/quotes").json()["data"] == []
    with django_capture_on_commit_callbacks(execute=True):
        ctx["api"].post(f"/api/quotes/{draft['id']}/send", {})
    quotes = api.get("/api/portal/quotes").json()["data"]
    assert quotes[0]["canDecide"] is True and "ownerName" not in quotes[0]
    with django_capture_on_commit_callbacks(execute=True):
        r = api.post(f"/api/portal/quotes/{draft['id']}/decision", {"decision": "ACCEPT"}, format="json")
    assert r.status_code == 200, r.content
    assert r.json()["data"]["status"] == "ACCEPTED"
    ctx["project"].refresh_from_db()
    assert ctx["project"].status == Project.Status.CLOSED_WON
    staff = ctx["api"].get(f"/api/quotes/{draft['id']}").json()["data"]
    assert staff["decidedVia"] == "PORTAL"
    assert any("ACCEPTÉ" in m.subject for m in mailoutbox)  # le commercial est prévenu
    assert AuditLog.objects.filter(action="QUOTE_ACCEPTED", user__isnull=True).exists()


def test_refus_en_ligne_exige_un_motif(ctx, mailoutbox, django_capture_on_commit_callbacks):
    quote = make_quote(ctx)
    api = _portal(ctx, mailoutbox, django_capture_on_commit_callbacks)
    r = api.post(f"/api/portal/quotes/{quote['id']}/decision", {"decision": "REFUSE"}, format="json")
    assert r.status_code == 400 and r.json()["error"]["code"] == "REASON_REQUIRED"
    r = api.post(f"/api/portal/quotes/{quote['id']}/decision",
                 {"decision": "REFUSE", "reason": "Budget reporté"}, format="json")
    assert r.status_code == 200 and r.json()["data"]["status"] == "REFUSED"


def test_factures_paiements_et_recus(ctx, mailoutbox, django_capture_on_commit_callbacks):
    inv = make_invoice(ctx)
    pay = client_for(ctx["admin"]).post(f"/api/invoices/{inv['id']}/payments",
                                        {"amount": 500000, "paidOn": timezone.localdate().isoformat(), "method": "CASH"})
    api = _portal(ctx, mailoutbox, django_capture_on_commit_callbacks)
    invoices = api.get("/api/portal/invoices").json()["data"]
    assert invoices[0]["reference"] == inv["reference"] and invoices[0]["status"] == "PARTIALLY_PAID"
    payments = api.get("/api/portal/payments").json()["data"]
    assert payments[0]["reference"] == pay.json()["data"]["reference"]
    assert api.get(f"/api/portal/invoices/{inv['id']}/pdf").content[:4] == b"%PDF"
    assert api.get(f"/api/portal/payments/{payments[0]['id']}/receipt").content[:4] == b"%PDF"
    summary = api.get("/api/portal/me").json()["data"]["summary"]
    assert summary["invoicesUnpaid"] == 1 and summary["balanceDue"] == 2332000


def test_le_client_declare_un_paiement_valide_par_gtv(ctx, mailoutbox, django_capture_on_commit_callbacks):
    inv = make_invoice(ctx)
    api = _portal(ctx, mailoutbox, django_capture_on_commit_callbacks)
    url = f"/api/portal/invoices/{inv['id']}/pay"
    mailoutbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        r = api.post(url, {"method": "TRANSFER", "transactionRef": "VIR-42"}, format="json")
    assert r.status_code == 201, r.content
    data = r.json()["data"]
    # Déclaration seulement : ni facture payée ni reçu officiel tant que GTV n'a pas validé.
    assert data["payment"]["status"] == "PENDING"
    assert data["invoice"]["status"] == "ISSUED" and data["invoice"]["balanceDue"] == 2832000
    assert data["payment"]["method"] == "TRANSFER" and data["payment"]["transactionRef"] == "VIR-42"
    staff = ctx["api"].get(f"/api/invoices/{inv['id']}").json()["data"]
    assert staff["status"] == "ISSUED" and staff["amountPaid"] == 0
    assert staff["payments"][0]["status"] == "PENDING" and staff["payments"][0]["receivedByName"] == "Client (espace client)"
    blocked = ctx["api"].get(f"/api/payments/{data['payment']['id']}/receipt")
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "PAYMENT_PENDING"
    assert {m.to[0] for m in mailoutbox} == {ctx["owner"].email}  # notification interne, pas de reçu
    assert AuditLog.objects.filter(action="PAYMENT_DECLARED_BY_CLIENT").exists()
    # Une seconde déclaration couvrant le même solde est refusée.
    again = api.post(url, {"method": "TRANSFER", "transactionRef": "VIR-42"}, format="json")
    assert again.status_code == 409 and again.json()["error"]["code"] == "PAYMENT_ALREADY_PENDING"

    admin = client_for(ctx["admin"])
    confirmed = admin.post(f"/api/payments/{data['payment']['id']}/confirm", {}, format="json")
    assert confirmed.status_code == 200, confirmed.content
    assert confirmed.json()["data"]["status"] == "CONFIRMED"
    assert confirmed.json()["data"]["validatedByName"] == ctx["admin"].name
    staff = ctx["api"].get(f"/api/invoices/{inv['id']}").json()["data"]
    assert staff["status"] == "PAID" and staff["balanceDue"] == 0
    assert ctx["api"].get(f"/api/payments/{data['payment']['id']}/receipt").content[:4] == b"%PDF"
    assert AuditLog.objects.filter(action="PAYMENT_CONFIRMED").exists()
    paid_again = api.post(url, {"method": "TRANSFER", "transactionRef": "VIR-42"}, format="json")
    assert paid_again.status_code == 409 and paid_again.json()["error"]["code"] == "INVOICE_ALREADY_PAID"


def test_le_client_peut_declarer_un_acompte(ctx, mailoutbox, django_capture_on_commit_callbacks):
    inv = make_invoice(ctx)
    api = _portal(ctx, mailoutbox, django_capture_on_commit_callbacks)
    url = f"/api/portal/invoices/{inv['id']}/pay"
    r = api.post(url, {"method": "MOOV_MONEY", "transactionRef": "MM-1", "amount": 1000000}, format="json")
    assert r.status_code == 201, r.content
    assert r.json()["data"]["payment"]["amount"] == 1000000
    assert r.json()["data"]["invoice"]["status"] == "ISSUED"
    assert r.json()["data"]["invoice"]["balanceDue"] == 2832000
    too_much = api.post(url, {"method": "MOOV_MONEY", "transactionRef": "MM-2", "amount": 2000000}, format="json")
    assert too_much.status_code == 400 and too_much.json()["error"]["code"] == "AMOUNT_EXCEEDS_BALANCE"


@pytest.mark.parametrize("payload", [{"method": "TRANSFER"}, {"method": "CASH", "transactionRef": "X"}])
def test_paiement_client_mode_et_reference_controles(ctx, mailoutbox, django_capture_on_commit_callbacks, payload):
    inv = make_invoice(ctx)
    api = _portal(ctx, mailoutbox, django_capture_on_commit_callbacks)
    r = api.post(f"/api/portal/invoices/{inv['id']}/pay", payload, format="json")
    assert r.status_code == 400 and r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_un_client_ne_paie_pas_la_facture_d_un_autre(ctx, mailoutbox, django_capture_on_commit_callbacks):
    inv = make_invoice(ctx)
    create_client("Autre SA", email="autre@exemple.ga")
    api = _portal(ctx, mailoutbox, django_capture_on_commit_callbacks, email="autre@exemple.ga")
    r = api.post(f"/api/portal/invoices/{inv['id']}/pay",
                 {"method": "TRANSFER", "transactionRef": "X"}, format="json")
    assert r.status_code == 404


def test_le_client_corrige_ses_coordonnees(ctx, mailoutbox, django_capture_on_commit_callbacks):
    api = _portal(ctx, mailoutbox, django_capture_on_commit_callbacks)
    r = api.patch("/api/portal/company", {"phone": "+241 01 02 03 04", "consentMarketing": True, "name": "Piraté"},
                  format="json")
    assert r.status_code == 200, r.content
    body = r.json()["data"]
    assert body["phone"] == "+24101020304" and body["consentMarketing"] is True
    assert body["name"] == "Banque Atlantique"  # le nom commercial n'est pas modifiable par le client
    assert AuditLog.objects.filter(action="CLIENT_UPDATED_BY_CLIENT", user__isnull=True).exists()


def test_messagerie_dans_les_deux_sens(ctx, mailoutbox, django_capture_on_commit_callbacks):
    api = _portal(ctx, mailoutbox, django_capture_on_commit_callbacks)
    r = api.post("/api/portal/messages", {"body": "Bonjour, une question sur le devis."}, format="json")
    assert r.status_code == 201
    staff = ctx["api"]
    threads = staff.get("/api/messages/threads").json()["data"]
    assert threads[0]["unread"] == 1 and threads[0]["clientName"] == "Banque Atlantique"
    staff.get(f"/api/clients/{ctx['client'].id}/messages")
    assert staff.get("/api/messages/threads").json()["data"][0]["unread"] == 0
    staff.post(f"/api/clients/{ctx['client'].id}/messages", {"body": "Note interne", "isInternal": True})
    with django_capture_on_commit_callbacks(execute=True):
        staff.post(f"/api/clients/{ctx['client'].id}/messages", {"body": "Bonjour, voici la réponse."})
    visible = api.get("/api/portal/messages").json()["data"]
    assert [m["body"] for m in visible] == ["Bonjour, une question sur le devis.", "Bonjour, voici la réponse."]
    assert all("isInternal" not in m for m in visible)
    assert Message.objects.filter(is_internal=True).count() == 1
    assert any("Nouveau message" in m.subject for m in mailoutbox)


def test_csrf_exige_dans_l_espace_client(ctx, api_csrf, mailoutbox, django_capture_on_commit_callbacks):
    token = _login_link("compta@banque.ga", mailoutbox, django_capture_on_commit_callbacks)
    api_csrf.get("/api/auth/csrf")
    assert api_csrf.post("/api/portal/login", {"token": token}, format="json").status_code == 403
    r = api_csrf.post("/api/portal/login", {"token": token}, format="json", **api_csrf.csrf_headers())
    assert r.status_code == 200
    assert api_csrf.patch("/api/portal/company", {"phone": "+24101020304"}, format="json").status_code == 403
    assert api_csrf.patch("/api/portal/company", {"phone": "+24101020304"}, format="json",
                          **api_csrf.csrf_headers()).status_code == 200


def test_admin_et_dg_voient_les_fils_mais_le_dg_n_ecrit_pas(ctx):
    from accounts.models import Role
    from core.tests.factories import create_user

    assert client_for(ctx["admin"]).get("/api/messages/threads").status_code == 200
    dg = client_for(create_user(Role.DG))
    assert dg.get("/api/messages/threads").status_code == 200
    assert dg.post(f"/api/clients/{ctx['client'].id}/messages", {"body": "Bonjour"}, format="json").status_code == 403


def test_empreintes_changent_a_la_reception_d_un_document(ctx, mailoutbox, django_capture_on_commit_callbacks):
    draft = make_quote(ctx, send=False)
    api = _portal(ctx, mailoutbox, django_capture_on_commit_callbacks)
    before = api.get("/api/portal/updates").json()["data"]
    assert api.get("/api/portal/updates").json()["data"] == before  # stable sans changement
    with django_capture_on_commit_callbacks(execute=True):
        ctx["api"].post(f"/api/quotes/{draft['id']}/send", {})
    after = api.get("/api/portal/updates").json()["data"]
    assert after["documents"] != before["documents"] and after["messages"] == before["messages"]
    ctx["api"].post(f"/api/clients/{ctx['client'].id}/messages", {"body": "Note", "isInternal": True})
    assert api.get("/api/portal/updates").json()["data"] == after  # une note interne reste invisible
    ctx["api"].post(f"/api/clients/{ctx['client'].id}/messages", {"body": "Bonjour"})
    assert api.get("/api/portal/updates").json()["data"]["messages"] != after["messages"]
    assert APIClient().get("/api/portal/updates").status_code == 401
