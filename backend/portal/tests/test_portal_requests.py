"""Demandes depuis l'espace client, audiences proposées, destinataire et liens des e-mails."""

import re

import pytest

from accounts.models import Role
from audience.models import AudienceDataset
from core.tests.factories import client_for, create_format, create_line, create_user, setup_catalog
from crm.models import Client
from quotes.models import QuoteRequest

pytestmark = pytest.mark.django_db


@pytest.fixture
def ctx():
    admin = create_user(Role.ADMIN)
    return {**setup_catalog(admin), "admin": admin, "api": client_for(admin)}


def visitor_payload(ctx, company, name, email):
    return {
        "rateCardId": str(ctx["card"].id),
        "brief": {"objective": "NOTORIETE"},
        "contact": {"companyName": company, "fullName": name, "email": email},
        "selections": [{"formatId": str(ctx["fmt_a"].id), "daypart": "PRIME", "channel": "GTV1", "quantity": 2}],
    }


def login_from(mail_body):
    token = re.search(r"/espace-client/connexion/([\w-]+)", mail_body).group(1)
    api = client_for()
    assert api.post("/api/portal/login", {"token": token}).status_code == 200
    return api


def send_quote_for(ctx, reference, capture, mailoutbox):
    with capture(execute=True):
        quote_id = ctx["api"].post(f"/api/visitor/quote-requests/{reference}/quote", {}).json()["data"]["quoteId"]
    mailoutbox.clear()
    with capture(execute=True):
        assert ctx["api"].post(f"/api/quotes/{quote_id}/send", {}).status_code == 200
    return mailoutbox[-1]


def test_meme_email_autre_entreprise_devis_au_bon_nom_avec_lien_cliquable(
    ctx, django_capture_on_commit_callbacks, mailoutbox
):
    refs = []
    for company, name in (("Alpha", "Awa Mbala"), ("Bravo", "Boris Obame")):
        with django_capture_on_commit_callbacks(execute=True):
            r = client_for().post("/api/public/quote-requests", visitor_payload(ctx, company, name, "a@x.ga"))
        refs.append(r.json()["data"]["reference"])
    # Le visiteur ne crée pas de fiche : chaque demande est qualifiée séparément.
    assert Client.objects.count() == 0
    send_quote_for(ctx, refs[0], django_capture_on_commit_callbacks, mailoutbox)
    mail = send_quote_for(ctx, refs[1], django_capture_on_commit_callbacks, mailoutbox)
    assert sorted(Client.objects.filter(email="a@x.ga").values_list("name", flat=True)) == ["Alpha", "Bravo"]
    assert mail.to == ["a@x.ga"] and mail.body.startswith("Bonjour Boris Obame,") and "Alpha" not in mail.body
    assert re.search(r'<a href="http[^"]+/espace-client/connexion/[\w-]+">', mail.alternatives[0][0])
    me = login_from(mail.body).get("/api/portal/me").json()["data"]
    assert me["client"]["name"] == "Bravo"


def test_demande_depuis_l_espace_client_puis_devis(ctx, django_capture_on_commit_callbacks, mailoutbox):
    with django_capture_on_commit_callbacks(execute=True):
        r = client_for().post("/api/public/quote-requests", visitor_payload(ctx, "Alpha", "Awa Mbala", "a@x.ga"))
    # L'accès portail est délivré avec le devis, une fois la demande qualifiée.
    mail = send_quote_for(ctx, r.json()["data"]["reference"], django_capture_on_commit_callbacks, mailoutbox)
    portal = login_from(mail.body)
    catalog = portal.get("/api/portal/catalog").json()["data"]
    assert catalog["rateCard"]["id"] == str(ctx["card"].id) and len(catalog["lines"]) == 2

    payload = visitor_payload(ctx, "x", "x", "intrus@x.ga")  # contact ignoré : la session fait foi
    with django_capture_on_commit_callbacks(execute=True):
        r = portal.post("/api/portal/requests", payload)
    assert r.status_code == 201, r.content
    reference = r.json()["data"]["reference"]
    qr = QuoteRequest.objects.get(reference=reference)
    assert (qr.advertiser.client.name, qr.contact.email) == ("Alpha", "a@x.ga")
    assert Client.objects.count() == 1
    assert reference in [x["reference"] for x in portal.get("/api/portal/requests").json()["data"]]
    assert reference in [x["reference"] for x in ctx["api"].get("/api/visitor/quote-requests").json()["data"]]
    mail = send_quote_for(ctx, reference, django_capture_on_commit_callbacks, mailoutbox)
    assert mail.to == ["a@x.ga"]


def test_grille_sans_audience_propose_quand_meme_les_segments(ctx):
    ctx["card"].lines.all().delete()
    create_line(ctx["card"], create_format("NEUF"))
    assert AudienceDataset.objects.exists()
    assert client_for().get("/api/public/catalog").json()["data"]["segments"] == ["FEMMES_25_49"]
