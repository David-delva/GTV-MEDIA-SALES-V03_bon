"""Corbeille, Assistants de campagne (offres) et règles de saisie."""

import pytest

from accounts.models import Role
from core.models import TrashItem
from core.tests.factories import (
    client_for,
    create_format,
    create_line,
    create_rate_card,
    create_user,
)
from pricing.models import RateCardLine
from quotes.models import Quote

pytestmark = pytest.mark.django_db


@pytest.fixture
def card():
    admin = create_user(Role.ADMIN)
    return {
        "admin": admin,
        "api": client_for(admin),
        "card": create_rate_card(admin, status="DRAFT", is_default=False),
        "fmt": create_format(),
    }


def _payload(fmt, **over):
    return {
        "formatId": str(fmt.id),
        "daypart": "PRIME",
        "channel": "GABON 24",
        "grossPrice": 1000,
        **over,
    }


def test_creer_modifier_supprimer_et_restaurer_un_assistant_sur_une_grille_brouillon(card):
    api, base = card["api"], f"/api/rate-cards/{card['card'].id}/offers"
    created = api.post(base, _payload(card["fmt"]), format="json")
    assert created.status_code == 201, created.content
    line_id = created.json()["data"]["id"]
    assert created.json()["data"]["currency"] == "FCFA"
    assert api.patch(f"{base}/{line_id}", {"grossPrice": 2500}, format="json").status_code == 200
    assert api.delete(f"{base}/{line_id}").status_code == 204
    assert not RateCardLine.objects.filter(pk=line_id).exists()
    item = api.get("/api/trash").json()["data"][0]
    assert item["kind"] == "rate_card_line"
    assert api.post(f"/api/trash/{item['id']}/restore").status_code == 200
    assert RateCardLine.objects.get(pk=line_id).gross_price == 2500
    assert not TrashItem.objects.exists()


def test_offers_interdit_sur_grille_active_ou_archivee(card):
    active = create_rate_card(card["admin"], status="ACTIVE")
    line = create_line(active, card["fmt"], channel="GABON 24")
    api, base = card["api"], f"/api/rate-cards/{active.id}/offers"
    for r in (
        api.post(base, _payload(create_format()), format="json"),
        api.patch(f"{base}/{line.id}", {"grossPrice": 2500}, format="json"),
        api.delete(f"{base}/{line.id}"),
    ):
        assert r.status_code == 409 and r.json()["error"]["code"] == "RATE_CARD_NOT_DRAFT"


def test_restauration_offre_refusee_apres_activation_de_la_grille(card):
    line = create_line(card["card"], card["fmt"], channel="GABON 24")
    keep = create_line(card["card"], create_format(), channel="GTV1")
    api = card["api"]
    assert api.delete(f"/api/rate-cards/{card['card'].id}/offers/{line.id}").status_code == 204
    assert api.patch(f"/api/rate-cards/{card['card'].id}/activate").status_code == 200
    item = TrashItem.objects.get()
    r = api.post(f"/api/trash/{item.id}/restore")
    assert r.status_code == 409 and r.json()["error"]["code"] == "RESTORE_CONFLICT"
    assert RateCardLine.objects.filter(pk=keep.pk).exists()


def test_restauration_refusee_si_une_offre_identique_existe(card):
    line = create_line(card["card"], card["fmt"], channel="GABON 24")
    api, base = card["api"], f"/api/rate-cards/{card['card'].id}/offers"
    assert api.delete(f"{base}/{line.id}").status_code == 204
    assert api.post(base, _payload(card["fmt"]), format="json").status_code == 201
    item = TrashItem.objects.get()
    r = api.post(f"/api/trash/{item.id}/restore")
    assert r.status_code == 409 and r.json()["error"]["code"] == "RESTORE_CONFLICT"
    assert TrashItem.objects.filter(pk=item.pk).exists()  # rien n'est perdu


def test_un_commercial_ne_voit_que_ses_suppressions(card):
    line = create_line(card["card"], card["fmt"])
    card["api"].delete(f"/api/rate-cards/{card['card'].id}/offers/{line.id}")
    other = client_for(create_user(Role.COMMERCIAL))
    assert other.get("/api/trash").json()["data"] == []
    assert other.post(f"/api/trash/{TrashItem.objects.get().id}/restore").status_code == 404


def test_devis_supprime_puis_restaure_avec_ses_lignes(card):
    from crm.models import Client

    client = Client.objects.create(name="Client test")
    api = card["api"]
    body = {
        "clientId": str(client.id),
        "subject": "Campagne",
        "lines": [{"label": "Spot", "quantity": 2, "unitPriceHt": 1000}],
    }
    created = api.post("/api/quotes", body, format="json")
    assert created.status_code == 201, created.content
    quote = Quote.objects.get()
    reference, created_at = quote.reference, quote.created_at
    assert api.delete(f"/api/quotes/{quote.id}").status_code == 204
    assert not Quote.objects.exists()
    # le numéro libéré est repris par un nouveau devis : la restauration en attribue un autre
    api.post("/api/quotes", body, format="json")
    assert Quote.objects.get().reference == reference
    assert api.post(f"/api/trash/{TrashItem.objects.get().id}/restore").status_code == 200
    restored = Quote.objects.get(pk=quote.pk)
    assert restored.reference != reference and restored.created_at == created_at
    assert restored.lines.count() == 1


@pytest.mark.parametrize(
    "contact, field",
    [
        ({"fullName": "Awa Mba"}, "fullName"),
        ({"fullName": "Awa Mbala 2"}, "fullName"),
        ({"phone": "+2410102030"}, "phone"),
        ({"phone": "01020304"}, "phone"),
        ({"city": "Libreville 2"}, "city"),
    ],
)
def test_regles_de_saisie_des_coordonnees(contact, field):
    payload = {
        "brief": {"objective": "NOTORIETE"},
        "selections": [],
        "contact": {
            "companyName": "Studio 54",
            "fullName": "Awa Mbala",
            "email": "a@x.ga",
            **contact,
        },
    }
    r = client_for().post("/api/public/quote-requests", payload, format="json")
    assert r.status_code == 400 and field in r.content.decode()


def test_ligne_retiree_d_un_devis_restauree_avec_les_totaux(card):
    from crm.models import Client

    client = Client.objects.create(name="Client test")
    api = card["api"]
    body = {
        "clientId": str(client.id),
        "subject": "Campagne",
        "lines": [
            {"label": "Spot", "quantity": 2, "unitPriceHt": 1000},
            {"label": "Habillage", "quantity": 1, "unitPriceHt": 500},
        ],
    }
    api.post("/api/quotes", body, format="json")
    quote = Quote.objects.get()
    total = quote.total_ht
    kept = quote.lines.get(label="Spot")
    r = api.patch(
        f"/api/quotes/{quote.id}",
        {"lines": [{"id": str(kept.id), "quantity": 2, "discountPct": 0}]},
        format="json",
    )
    assert r.status_code == 200, r.content
    assert api.post(f"/api/trash/{TrashItem.objects.get().id}/restore").status_code == 200
    quote.refresh_from_db()
    assert quote.lines.count() == 2 and quote.total_ht == total
