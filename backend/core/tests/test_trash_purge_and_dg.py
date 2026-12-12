"""Corbeille (zones, suppression définitive, demandes), rôle DG (lecture seule) et aperçu admin du portail."""

import pytest
from django.utils import timezone

from accounts.models import Role
from core.models import TrashItem
from core.tests.factories import (
    client_for,
    create_format,
    create_line,
    create_rate_card,
    create_user,
)
from crm.models import Advertiser, Client, Contact
from quotes.models import Quote, QuoteRequest

pytestmark = pytest.mark.django_db


def _request(reference="DEM-2026-0100"):
    adv = Advertiser.objects.create(company_name="Hôtel Okoumé", city="Libreville", tax_id="NIF-1")
    contact = Contact.objects.create(
        advertiser=adv, full_name="M. Nzé", email="d@okoume.ga", phone="+241 077"
    )
    return QuoteRequest.objects.create(
        reference=reference,
        advertiser=adv,
        contact=contact,
        objective="NOTORIETE",
        status=QuoteRequest.Status.SOUMISE,
        submitted_at=timezone.now(),
        plan_snapshot={"plan": []},
    )


def _delete_a_line():
    admin = create_user(Role.ADMIN)
    card, fmt = create_rate_card(admin, status="DRAFT", is_default=False), create_format()
    line = create_line(card, fmt)
    api = client_for(admin)
    assert api.delete(f"/api/rate-cards/{card.id}/offers/{line.id}").status_code == 204
    return admin, api


def test_la_corbeille_indique_la_zone_d_origine():
    _, api = _delete_a_line()
    item = api.get("/api/trash").json()["data"][0]
    assert item["zone"] == "admin_rates" and "assistant de campagne" in item["zoneLabel"]


def test_suppression_definitive_d_un_element():
    _, api = _delete_a_line()
    item = TrashItem.objects.get()
    assert api.delete(f"/api/trash/{item.id}").status_code == 204
    assert not TrashItem.objects.exists()
    assert api.post(f"/api/trash/{item.id}/restore").status_code == 404  # plus restaurable


def test_vider_une_zone_ne_touche_pas_aux_autres():
    admin, api = _delete_a_line()
    qr = _request()
    assert api.delete(f"/api/visitor/quote-requests/{qr.reference}").status_code == 204
    assert TrashItem.objects.count() == 2
    assert (
        api.post("/api/trash/empty", {"zone": "requests"}, format="json").json()["data"]["deleted"]
        == 1
    )
    assert list(TrashItem.objects.values_list("kind", flat=True)) == ["rate_card_line"]


def test_un_commercial_ne_supprime_pas_definitivement_ce_qu_il_ne_voit_pas():
    _delete_a_line()
    other = client_for(create_user(Role.COMMERCIAL))
    assert other.delete(f"/api/trash/{TrashItem.objects.get().id}").status_code == 404
    assert TrashItem.objects.count() == 1


def test_demande_supprimee_puis_restauree():
    api = client_for(create_user(Role.COMMERCIAL))
    qr = _request()
    assert api.delete(f"/api/visitor/quote-requests/{qr.reference}").status_code == 204
    assert api.get("/api/visitor/quote-requests").json()["data"] == []  # masquée de la boîte
    item = api.get("/api/trash").json()["data"][0]
    assert item["zone"] == "requests" and item["kind"] == "quote_request"
    assert api.post(f"/api/trash/{item['id']}/restore").status_code == 200
    assert len(api.get("/api/visitor/quote-requests").json()["data"]) == 1


def test_demande_supprimee_definitivement_disparait_de_la_base():
    api = client_for(create_user(Role.COMMERCIAL))
    qr = _request()
    api.delete(f"/api/visitor/quote-requests/{qr.reference}")
    api.delete(f"/api/trash/{TrashItem.objects.get().id}")
    assert not QuoteRequest.objects.filter(pk=qr.pk).exists()


def test_demande_avec_devis_envoye_ne_se_supprime_pas():
    api = client_for(create_user(Role.ADMIN))
    qr = _request()
    client = Client.objects.create(name="Okoumé")
    Quote.objects.create(
        reference="DEV-2026-0001",
        quote_request=qr,
        client=client,
        total_ht=1,
        tva_rate=0,
        total_ttc=1,
        status=Quote.Status.SENT,
    )
    r = api.delete(f"/api/visitor/quote-requests/{qr.reference}")
    assert r.status_code == 409 and r.json()["error"]["code"] == "REQUEST_IN_USE"


def test_le_dg_lit_tout_mais_ne_modifie_rien():
    dg = client_for(create_user(Role.DG))
    qr = _request()
    assert dg.get("/api/visitor/quote-requests").status_code == 200
    assert dg.get("/api/trash").status_code == 200
    assert dg.get("/api/messages/threads").status_code == 200
    assert dg.get("/api/dashboard").status_code == 200
    for response in (
        dg.delete(f"/api/visitor/quote-requests/{qr.reference}"),
        dg.patch(
            f"/api/visitor/quote-requests/{qr.reference}/status", {"status": "CLOS"}, format="json"
        ),
        dg.post("/api/trash/empty", {}, format="json"),
        dg.post("/api/quotes", {}, format="json"),
        dg.post(f"/api/clients/{Client.objects.create(name='X').id}/portal-access"),
    ):
        assert response.status_code == 403
    assert QuoteRequest.objects.get(pk=qr.pk).deleted_at is None


def test_le_dg_ne_marque_pas_les_messages_comme_lus():
    from quotes.models import Message

    client = Client.objects.create(name="Okoumé")
    Message.objects.create(client=client, author_type=Message.AuthorType.PROSPECT, body="Bonjour")
    assert (
        client_for(create_user(Role.DG)).get(f"/api/clients/{client.id}/messages").status_code
        == 200
    )
    assert Message.objects.get().read_at is None
    assert (
        client_for(create_user(Role.COMMERCIAL))
        .get(f"/api/clients/{client.id}/messages")
        .status_code
        == 200
    )
    assert Message.objects.get().read_at is not None


def test_l_admin_ouvre_l_espace_client_en_consultation_seule():
    client = Client.objects.create(name="Okoumé")
    api = client_for(create_user(Role.ADMIN))
    assert api.post(f"/api/clients/{client.id}/portal-access").status_code == 200
    me = api.get("/api/portal/me")
    assert me.status_code == 200 and me.json()["data"]["preview"] is True
    assert me.json()["data"]["client"]["name"] == "Okoumé"
    blocked = api.patch("/api/portal/company", {"name": "Autre"}, format="json")
    assert blocked.status_code == 403
    assert api.post("/api/portal/logout").status_code == 204
    assert api.get("/api/portal/me").status_code == 401


def test_un_commercial_n_ouvre_pas_l_espace_client():
    client = Client.objects.create(name="Okoumé")
    assert (
        client_for(create_user(Role.COMMERCIAL))
        .post(f"/api/clients/{client.id}/portal-access")
        .status_code
        == 403
    )
