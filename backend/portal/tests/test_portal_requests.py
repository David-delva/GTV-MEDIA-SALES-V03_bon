"""Demandes depuis l'espace client, audiences proposées, destinataire et liens des e-mails."""

import re

import pytest

from accounts.models import Role
from audience.models import AudienceDataset
from core.tests.factories import client_for, create_format, create_line, create_user, setup_catalog
from crm.models import Client
from portal.tests.helpers import ACTIVATION, PASSWORD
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
        "selections": [
            {"formatId": str(ctx["fmt_a"].id), "daypart": "PRIME", "channel": "GTV1", "quantity": 2}
        ],
    }


def login_from(mail_body):
    """Active le compte avec le lien joint à l'e-mail du document (session ouverte sur son entreprise)."""
    token = ACTIVATION.search(mail_body).group(1)
    api = client_for()
    r = api.post(f"/api/portal/activate/{token}", {"password": PASSWORD, "fullName": "Awa Mbala"})
    assert r.status_code == 200 and r.json()["data"]["step"] == "done", r.content
    return api


def send_quote_for(ctx, reference, capture, mailoutbox, sent=None):
    """Demande -> devis -> envoi ; renvoie l'e-mail reçu (``sent`` reçoit la réponse de l'envoi)."""
    with capture(execute=True):
        quote_id = (
            ctx["api"]
            .post(f"/api/visitor/quote-requests/{reference}/quote", {})
            .json()["data"]["quoteId"]
        )
    mailoutbox.clear()
    with capture(execute=True):
        r = ctx["api"].post(f"/api/quotes/{quote_id}/send", {})
    assert r.status_code == 200, r.content
    if sent is not None:
        sent.update(r.json()["data"])
    return mailoutbox[-1]


def test_meme_email_autre_entreprise_devis_au_bon_nom_sans_second_compte(
    ctx, django_capture_on_commit_callbacks, mailoutbox
):
    refs = []
    for company, name in (("Alpha", "Awa Mbala"), ("Bravo", "Boris Obame")):
        with django_capture_on_commit_callbacks(execute=True):
            r = client_for().post(
                "/api/public/quote-requests", visitor_payload(ctx, company, name, "a@x.ga")
            )
        refs.append(r.json()["data"]["reference"])
    # Le visiteur ne crée pas de fiche : chaque demande est qualifiée séparément.
    assert Client.objects.count() == 0
    first, sent = send_quote_for(ctx, refs[0], django_capture_on_commit_callbacks, mailoutbox), {}
    mail = send_quote_for(ctx, refs[1], django_capture_on_commit_callbacks, mailoutbox, sent)
    assert sorted(Client.objects.filter(email="a@x.ga").values_list("name", flat=True)) == [
        "Alpha",
        "Bravo",
    ]
    assert (
        mail.to == ["a@x.ga"]
        and mail.body.startswith("Bonjour Boris Obame,")
        and "Alpha" not in mail.body
    )
    # Lien vers le document (connexion exigée), jamais de connexion directe.
    assert re.search(r'<a href="http[^"]+/espace-client/devis/[\w-]+">', mail.alternatives[0][0])
    assert "/espace-client/connexion/" not in mail.body
    # Une adresse = un compte = une entreprise : pas d'accès à Bravo, et le commercial est prévenu.
    assert ACTIVATION.search(mail.body) is None
    assert "Alpha" in sent["portalWarning"]
    me = login_from(first.body).get("/api/portal/me").json()["data"]
    assert me["client"]["name"] == "Alpha"


def test_demande_depuis_l_espace_client_puis_devis(
    ctx, django_capture_on_commit_callbacks, mailoutbox
):
    with django_capture_on_commit_callbacks(execute=True):
        r = client_for().post(
            "/api/public/quote-requests", visitor_payload(ctx, "Alpha", "Awa Mbala", "a@x.ga")
        )
    # L'accès portail est délivré avec le devis, une fois la demande qualifiée.
    mail = send_quote_for(
        ctx, r.json()["data"]["reference"], django_capture_on_commit_callbacks, mailoutbox
    )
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
    assert reference in [
        x["reference"] for x in ctx["api"].get("/api/visitor/quote-requests").json()["data"]
    ]
    mail = send_quote_for(ctx, reference, django_capture_on_commit_callbacks, mailoutbox)
    assert mail.to == ["a@x.ga"]


def test_grille_sans_audience_propose_quand_meme_les_segments(ctx):
    ctx["card"].lines.all().delete()
    create_line(ctx["card"], create_format("NEUF"))
    assert AudienceDataset.objects.exists()
    assert client_for().get("/api/public/catalog").json()["data"]["segments"] == ["FEMMES_25_49"]


def test_demande_d_un_collegue_porte_son_nom_et_son_email(ctx):
    from core.tests.factories import create_client
    from portal.models import PortalUser
    from portal.tests.helpers import portal_api

    company = create_client(
        "Beta", email="contact@beta.ga", full_name="Contact Fiche", phone="+24101000000"
    )
    member = portal_api(company, "collegue@beta.ga")
    member_user = PortalUser.objects.get(email="collegue@beta.ga")
    member_user.full_name, member_user.phone = "Chloé Collègue", "+24107000000"
    member_user.save(update_fields=["full_name", "phone"])
    r = member.post("/api/portal/requests", visitor_payload(ctx, "x", "x", "intrus@x.ga"))
    assert r.status_code == 201, r.content
    qr = QuoteRequest.objects.get(reference=r.json()["data"]["reference"])
    assert (qr.contact.full_name, qr.contact.email, qr.contact.phone) == (
        "Chloé Collègue",
        "collegue@beta.ga",
        "+24107000000",
    )
    assert qr.advertiser.client == company
