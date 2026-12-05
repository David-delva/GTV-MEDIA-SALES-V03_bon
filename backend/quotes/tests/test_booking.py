"""Réservation des créneaux : capacités, option, réservation ferme, libération, forçage."""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Role
from billing.tests.helpers import make_quote, sales_context
from core.errors import AppError
from core.models import TrashItem
from core.tests.factories import client_for, create_user
from portal.access import new_login_token
from quotes import booking, sales
from quotes.models import Quote, QuoteRequest, SlotCapacity

pytestmark = pytest.mark.django_db


@pytest.fixture
def ctx():
    data = sales_context()
    data["start"] = timezone.localdate() + timedelta(days=10)
    data["end"] = data["start"] + timedelta(days=1)  # 2 jours
    data["project"].refresh_from_db()  # le projet a été soumis par l'API
    data["project"].campaign_start, data["project"].campaign_end = data["start"], data["end"]
    data["project"].save()
    SlotCapacity.objects.create(channel="GTV1", daypart="PRIME", spots_per_day=3)
    return data


def _direct(ctx, quantity, start=None, end=None, api=None):
    api = api or ctx["api"]
    line = {"formatId": str(ctx["fmt_a"].id), "daypart": "PRIME", "channel": "GTV1", "quantity": quantity}
    if start:
        line |= {"startDate": start.isoformat(), "endDate": end.isoformat()}
    r = api.post("/api/quotes", {"clientId": str(ctx["client"].id), "subject": "Promo", "lines": [line]})
    assert r.status_code == 201, r.content
    return r.json()["data"]


def _send(api, quote, **payload):
    return api.post(f"/api/quotes/{quote['id']}/send", payload)


def _cell(ctx, day):
    r = ctx["api"].get(f"/api/availability?start={day.isoformat()}&days=1")
    assert r.status_code == 200, r.content
    cell = r.json()["data"]["slots"][0]["cells"][0]
    return cell["optioned"], cell["booked"]


def test_repartition_egale_et_week_end():
    monday = timezone.localdate() - timedelta(days=timezone.localdate().weekday())
    shares = booking.spread("PRIME", 7, monday, monday + timedelta(days=2))
    assert sorted(shares.values()) == [2, 2, 3]
    weekend = booking.spread("WEEKEND", 4, monday, monday + timedelta(days=6))
    assert [d.weekday() for d in weekend] == [5, 6] and sum(weekend.values()) == 4


def test_la_periode_de_campagne_est_reprise_et_option_puis_ferme(ctx):
    quote = make_quote(ctx, send=False)
    assert quote["lines"][0]["startDate"] == ctx["start"].isoformat()
    assert _cell(ctx, ctx["start"]) == (0, 0)  # un brouillon n'occupe rien
    assert _send(ctx["api"], quote).status_code == 200
    assert _cell(ctx, ctx["start"]) == (2, 0)  # 4 passages sur 2 jours
    ctx["api"].post(f"/api/quotes/{quote['id']}/decision", {"decision": "ACCEPT"})
    assert _cell(ctx, ctx["start"]) == (0, 2)


def test_creneau_complet_refuse_l_envoi_meme_avec_un_motif(ctx):
    first = _direct(ctx, 4, ctx["start"], ctx["end"])
    assert _send(ctx["api"], first).status_code == 200
    second = _direct(ctx, 4, ctx["start"], ctx["end"])
    r = _send(ctx["api"], second)
    assert r.status_code == 409 and r.json()["error"]["code"] == "SLOT_FULL"
    assert "1 libre(s)" in r.json()["error"]["message"]
    for api in (ctx["api"], client_for(ctx["admin"])):
        r = _send(api, second, forceReason="Accord direction")
        assert r.status_code == 409 and "choisir un autre créneau" in r.json()["error"]["message"]
    assert Quote.objects.get(pk=second["id"]).status == "DRAFT"
    assert _cell(ctx, ctx["start"]) == (2, 0)  # seules les places du premier devis sont prises


def test_refus_expiration_et_suppression_liberent_les_places(ctx):
    quote = _direct(ctx, 6, ctx["start"], ctx["end"])
    _send(ctx["api"], quote)
    assert _cell(ctx, ctx["start"]) == (3, 0)
    Quote.objects.filter(pk=quote["id"]).update(valid_until=timezone.localdate() - timedelta(days=1))
    assert _cell(ctx, ctx["start"]) == (0, 0)
    Quote.objects.filter(pk=quote["id"]).update(valid_until=ctx["end"])
    ctx["api"].post(f"/api/quotes/{quote['id']}/decision", {"decision": "REFUSE", "reason": "Budget"})
    assert _cell(ctx, ctx["start"]) == (0, 0)


def test_restauration_sur_creneau_repris_revient_en_brouillon(ctx):
    quote = _direct(ctx, 6, ctx["start"], ctx["end"])
    _send(ctx["api"], quote)
    assert ctx["api"].delete(f"/api/quotes/{quote['id']}").status_code == 204
    other = _direct(ctx, 6, ctx["start"], ctx["end"])
    assert _send(ctx["api"], other).status_code == 200
    item = TrashItem.objects.get(object_id=quote["id"])
    r = client_for(ctx["admin"]).post(f"/api/trash/{item.id}/restore", {})
    assert r.status_code in (200, 204), r.content
    assert Quote.objects.get(pk=quote["id"]).status == "DRAFT"


def test_periode_exigee_sur_un_creneau_limite_seulement(ctx):
    quote = _direct(ctx, 1)
    r = _send(ctx["api"], quote)
    assert r.status_code == 409 and r.json()["error"]["code"] == "PERIOD_REQUIRED"
    line = quote["lines"][0]
    patch = {"id": line["id"], "quantity": 1, "discountPct": 0, "startDate": ctx["end"].isoformat(),
             "endDate": ctx["start"].isoformat()}
    r = ctx["api"].patch(f"/api/quotes/{quote['id']}", {"lines": [patch]})
    assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_PERIOD"
    SlotCapacity.objects.all().delete()  # sans capacité : illimité
    assert _send(ctx["api"], quote).status_code == 200


def test_capacites_et_confidentialite_entre_commerciaux(ctx):
    quote = _direct(ctx, 2, ctx["start"], ctx["end"])
    _send(ctx["api"], quote)
    other = client_for(create_user(Role.COMMERCIAL))
    url = f"/api/availability/detail?channel=GTV1&daypart=PRIME&date={ctx['start'].isoformat()}"
    assert ctx["api"].get(url).json()["data"][0]["clientName"] == "Banque Atlantique"
    hidden = other.get(url).json()["data"][0]
    assert hidden["clientName"] is None and hidden["quoteId"] is None and hidden["spots"] == 1
    admin = client_for(ctx["admin"])
    body = {"channel": "GTV1", "daypart": "DAY", "spotsPerDay": 8}
    assert other.put("/api/availability/capacities", body).status_code == 403
    r = admin.put("/api/availability/capacities", body)
    assert r.status_code == 200, r.content
    assert SlotCapacity.objects.get(daypart="DAY").spots_per_day == 8
    admin.put("/api/availability/capacities", body | {"spotsPerDay": None})
    assert not SlotCapacity.objects.filter(daypart="DAY").exists()
    assert admin.put("/api/availability/capacities", body | {"channel": "Inconnue"}).status_code == 400


def _request_body(ctx, quantity, start, end):
    return {
        "rateCardId": str(ctx["card"].id),
        "brief": {"objective": "NOTORIETE", "periodStart": start and start.isoformat(),
                  "periodEnd": end and end.isoformat()},
        "contact": {"companyName": "Acme", "fullName": "Awa Mboumba", "email": "awa@acme.ga"},
        "selections": [{"formatId": str(ctx["fmt_a"].id), "daypart": "PRIME", "channel": "GTV1",
                        "quantity": quantity}],
    }


def test_demande_refusee_sur_creneau_complet_site_public_et_espace_client(ctx):
    _send(ctx["api"], _direct(ctx, 4, ctx["start"], ctx["end"]))  # il reste 1 passage par jour
    portal = APIClient()
    token = new_login_token(ctx["client"])
    assert portal.post("/api/portal/login", {"token": token}, format="json").status_code == 200
    for api, url in ((APIClient(), "/api/public/quote-requests"), (portal, "/api/portal/requests")):
        before = QuoteRequest.objects.count()
        r = api.post(url, _request_body(ctx, 4, ctx["start"], ctx["end"]), format="json")
        assert r.status_code == 409, r.content
        message = r.json()["error"]["message"]
        assert "choisir un autre créneau" in message and "Offre(s) concernée(s)" in message
        assert "Banque" not in message  # jamais le nom d'un autre annonceur
        r = api.post(url, _request_body(ctx, 4, None, None), format="json")
        assert r.status_code == 400 and r.json()["error"]["code"] == "PERIOD_REQUIRED"
        assert QuoteRequest.objects.count() == before
        r = api.post(url, _request_body(ctx, 2, ctx["start"], ctx["end"]), format="json")
        assert r.status_code == 201, r.content


def test_demande_week_end_et_periode_passee(ctx):
    SlotCapacity.objects.filter(channel="GTV1").update(daypart="WEEKEND")
    monday = ctx["start"] - timedelta(days=ctx["start"].weekday()) + timedelta(days=7)
    item = {"channel": "GTV1", "daypart": "WEEKEND", "quantity": 1, "format_label": "Spot"}
    with pytest.raises(AppError, match="Week-end"):
        booking.check_request([item], monday, monday + timedelta(days=1))
    booking.check_request([item], monday, monday + timedelta(days=6))
    past = timezone.localdate() - timedelta(days=20)
    with pytest.raises(AppError, match="passée"):
        booking.check_request([item], past, past + timedelta(days=7))


def test_les_dates_demandees_sont_reprises_sur_le_devis(ctx):
    r = APIClient().post("/api/public/quote-requests", _request_body(ctx, 2, ctx["start"], ctx["end"]),
                         format="json")
    assert r.status_code == 201, r.content
    quote, _ = sales.create_quote_from_visitor_request(
        r.json()["data"]["reference"], {}, user=ctx["admin"], request=None)
    line = quote.lines.get()
    assert (line.start_date, line.end_date) == (ctx["start"], ctx["end"])
