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
from portal.tests.helpers import portal_api
from quotes import booking, sales
from quotes.models import AdBreak, Quote, QuoteLine, QuoteRequest, SlotCapacity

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
    line = {
        "formatId": str(ctx["fmt_a"].id),
        "daypart": "PRIME",
        "channel": "GTV1",
        "quantity": quantity,
    }
    if start:
        line |= {"startDate": start.isoformat(), "endDate": end.isoformat()}
    r = api.post(
        "/api/quotes", {"clientId": str(ctx["client"].id), "subject": "Promo", "lines": [line]}
    )
    assert r.status_code == 201, r.content
    return r.json()["data"]


def _send(api, quote, **payload):
    return api.post(f"/api/quotes/{quote['id']}/send", payload)


def _cell(ctx, day):
    r = ctx["api"].get(f"/api/availability?start={day.isoformat()}&days=1")
    assert r.status_code == 200, r.content
    slot = next(
        s for s in r.json()["data"]["slots"] if (s["channel"], s["daypart"]) == ("GTV1", "PRIME")
    )
    cell = slot["cells"][0]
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


def test_une_vente_sur_tranche_illimitee_apparait_dans_les_disponibilites(ctx):
    line = {
        "formatId": str(ctx["fmt_b"].id),
        "daypart": "DAY",
        "channel": "GTV1",
        "quantity": 2,
        "startDate": ctx["start"].isoformat(),
        "endDate": ctx["start"].isoformat(),
    }
    r = ctx["api"].post(
        "/api/quotes", {"clientId": str(ctx["client"].id), "subject": "Promo", "lines": [line]}
    )
    assert r.status_code == 201, r.content
    quote = r.json()["data"]
    day = ctx["start"].isoformat()

    def slot():
        data = ctx["api"].get(f"/api/availability?start={day}&days=1").json()["data"]
        return next(
            (s for s in data["slots"] if (s["channel"], s["daypart"]) == ("GTV1", "DAY")), None
        )

    assert slot() is None  # un brouillon ne réserve rien
    assert _send(ctx["api"], quote).status_code == 200
    assert slot()["capacity"] is None and slot()["cells"][0]["optioned"] == 2
    ctx["api"].post(f"/api/quotes/{quote['id']}/decision", {"decision": "ACCEPT"})
    assert slot()["cells"][0]["booked"] == 2


def test_creneau_complet_refuse_l_envoi_meme_avec_un_motif(ctx):
    first = _direct(ctx, 4, ctx["start"], ctx["end"])
    assert _send(ctx["api"], first).status_code == 200
    second = _direct(ctx, 4, ctx["start"], ctx["end"])
    for api in (ctx["api"], client_for(ctx["admin"])):
        r = _send(api, second)
        assert r.status_code == 409 and r.json()["error"]["code"] == "SLOT_FULL"
        assert "1 libre(s)" in r.json()["error"]["message"]
        assert "choisir un autre créneau" in r.json()["error"]["message"]
    assert Quote.objects.get(pk=second["id"]).status == "DRAFT"
    assert _cell(ctx, ctx["start"]) == (2, 0)  # seules les places du premier devis sont prises


def test_refus_expiration_et_suppression_liberent_les_places(ctx):
    quote = _direct(ctx, 6, ctx["start"], ctx["end"])
    _send(ctx["api"], quote)
    assert _cell(ctx, ctx["start"]) == (3, 0)
    Quote.objects.filter(pk=quote["id"]).update(
        valid_until=timezone.localdate() - timedelta(days=1)
    )
    assert _cell(ctx, ctx["start"]) == (0, 0)
    Quote.objects.filter(pk=quote["id"]).update(valid_until=ctx["end"])
    ctx["api"].post(
        f"/api/quotes/{quote['id']}/decision", {"decision": "REFUSE", "reason": "Budget"}
    )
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
    patch = {
        "id": line["id"],
        "quantity": 1,
        "discountPct": 0,
        "startDate": ctx["end"].isoformat(),
        "endDate": ctx["start"].isoformat(),
    }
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
    assert (
        admin.put("/api/availability/capacities", body | {"channel": "Inconnue"}).status_code == 400
    )


def _request_body(ctx, quantity, start, end):
    return {
        "rateCardId": str(ctx["card"].id),
        "brief": {
            "objective": "NOTORIETE",
            "periodStart": start and start.isoformat(),
            "periodEnd": end and end.isoformat(),
        },
        "contact": {"companyName": "Acme", "fullName": "Awa Mboumba", "email": "awa@acme.ga"},
        "selections": [
            {
                "formatId": str(ctx["fmt_a"].id),
                "daypart": "PRIME",
                "channel": "GTV1",
                "quantity": quantity,
            }
        ],
    }


def test_demande_refusee_sur_creneau_complet_site_public_et_espace_client(ctx):
    _send(ctx["api"], _direct(ctx, 4, ctx["start"], ctx["end"]))  # il reste 1 passage par jour
    portal = portal_api(ctx["client"], "acheteur@banque.ga")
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
    item = {
        "channel": "GTV1",
        "daypart": "WEEKEND",
        "quantity": 1,
        "format_label": "Spot",
        "format": None,
    }
    with pytest.raises(AppError, match="Week-end"):
        booking.check_request([item], monday, monday + timedelta(days=1))
    booking.check_request([item], monday, monday + timedelta(days=6))
    past = timezone.localdate() - timedelta(days=20)
    with pytest.raises(AppError, match="passée"):
        booking.check_request([item], past, past + timedelta(days=7))


def test_les_dates_demandees_sont_reprises_sur_le_devis(ctx):
    r = APIClient().post(
        "/api/public/quote-requests", _request_body(ctx, 2, ctx["start"], ctx["end"]), format="json"
    )
    assert r.status_code == 201, r.content
    quote, _ = sales.create_quote_from_visitor_request(
        r.json()["data"]["reference"], {}, user=ctx["admin"], request=None
    )
    line = quote.lines.get()
    assert (line.start_date, line.end_date) == (ctx["start"], ctx["end"])


# ── écrans publicitaires ─────────────────────────────────────────────────────


@pytest.fixture
def screen(ctx):
    ctx["fmt_a"].duration_sec = 30
    ctx["fmt_a"].save()
    return AdBreak.objects.create(
        channel="GTV1", daypart="PRIME", label="Avant le journal", air_time="19:55", duration_s=45
    )


def _with_screen(ctx, screen, quantity=2):
    line = {
        "formatId": str(ctx["fmt_a"].id),
        "daypart": "PRIME",
        "channel": "GTV1",
        "quantity": quantity,
        "adBreakId": str(screen.id),
        "startDate": ctx["start"].isoformat(),
        "endDate": ctx["end"].isoformat(),
    }
    r = ctx["api"].post(
        "/api/quotes", {"clientId": str(ctx["client"].id), "subject": "Promo", "lines": [line]}
    )
    assert r.status_code == 201, r.content
    return r.json()["data"]


def test_un_ecran_se_remplit_en_secondes(ctx, screen):
    first = _with_screen(ctx, screen)  # 30 s par jour sur 45
    assert first["lines"][0]["airTime"] == "19:55"
    assert _send(ctx["api"], first).status_code == 200
    second = _with_screen(ctx, screen)
    r = _send(ctx["api"], second)
    assert r.status_code == 409 and "15 libre(s)" in r.json()["error"]["message"]
    data = (
        ctx["api"].get(f"/api/availability?start={ctx['start'].isoformat()}&days=1").json()["data"]
    )
    assert data["slots"][0]["breaks"][0]["cells"][0]["optioned"] == 30
    query = (
        f"channel=GTV1&daypart=PRIME&formatId={ctx['fmt_a'].id}&quantity=2"
        f"&start={ctx['start'].isoformat()}&end={ctx['end'].isoformat()}"
    )
    option = APIClient().get(f"/api/public/ad-breaks?{query}").json()["data"][0]
    assert option["fits"] is False and "freeS" not in option
    mine = (
        ctx["api"]
        .get(f"/api/ad-breaks/options?{query}&excludeQuote={first['id']}")
        .json()["data"][0]
    )
    assert mine["fits"] is True


def test_ecran_sur_une_demande_repris_sur_le_devis(ctx, screen):
    body = _request_body(ctx, 2, ctx["start"], ctx["end"])
    body["selections"][0]["adBreakId"] = str(screen.id)
    r = APIClient().post("/api/public/quote-requests", body, format="json")
    assert r.status_code == 201, r.content
    quote, _ = sales.create_quote_from_visitor_request(
        r.json()["data"]["reference"], {}, user=ctx["admin"], request=None
    )
    assert quote.lines.get().ad_break_id == screen.id
    sales.send_quote(quote.id, user=ctx["admin"], request=None)
    r = APIClient().post("/api/public/quote-requests", body, format="json")
    assert r.status_code == 409 and "écran de 19:55" in r.json()["error"]["message"]
    body["selections"][0]["daypart"] = "DAY"
    assert APIClient().post("/api/public/quote-requests", body, format="json").status_code == 400


def test_gestion_des_ecrans_et_corbeille(ctx, screen):
    admin = client_for(ctx["admin"])
    body = {
        "channel": "GTV1",
        "daypart": "DAY",
        "label": "Midi",
        "airTime": "12:55",
        "durationS": 120,
        "days": [4, 0, 0],
    }
    assert ctx["api"].post("/api/ad-breaks", body).status_code == 403
    r = admin.post("/api/ad-breaks", body)
    assert r.status_code == 201, r.content
    assert r.json()["data"]["days"] == [0, 4] and r.json()["data"]["airTime"] == "12:55"
    new_id = r.json()["data"]["id"]
    assert admin.delete(f"/api/ad-breaks/{new_id}").status_code == 204
    item = TrashItem.objects.get(object_id=new_id)
    assert admin.post(f"/api/trash/{item.id}/restore", {}).status_code in (200, 204)
    assert AdBreak.objects.filter(pk=new_id).exists()
    _with_screen(ctx, screen)
    r = admin.delete(f"/api/ad-breaks/{screen.id}")
    assert r.status_code == 409 and r.json()["error"]["code"] == "AD_BREAK_USED"
    assert admin.patch(f"/api/ad-breaks/{screen.id}", {"isActive": False}).status_code == 200


# ── commande : annulation, programmation, conducteur ─────────────────────────


def _accepted(ctx, screen, quantity=2):
    quote = _with_screen(ctx, screen, quantity)
    assert _send(ctx["api"], quote).status_code == 200
    r = ctx["api"].post(f"/api/quotes/{quote['id']}/decision", {"decision": "ACCEPT"})
    assert r.status_code == 200, r.content
    return r.json()["data"]


def _used(ctx, screen):
    cell = booking.break_occupancy({screen.id}, ctx["start"], ctx["start"])[
        (screen.id, ctx["start"])
    ]
    return sum(cell)


def test_un_avoir_peut_annuler_la_commande_et_rendre_les_places(ctx, screen):
    admin = client_for(ctx["admin"])
    quote = _accepted(ctx, screen)
    invoice = ctx["api"].post(f"/api/quotes/{quote['id']}/invoice", {}).json()["data"]
    r = admin.post(f"/api/quotes/{quote['id']}/cancel", {"reason": "Campagne abandonnée"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "INVOICE_EXISTS"
    r = admin.post(
        f"/api/invoices/{invoice['id']}/credit-note",
        {"reason": "Campagne abandonnée", "cancelOrder": True},
    )
    assert r.status_code == 201, r.content
    assert Quote.objects.get(pk=quote["id"]).status == Quote.Status.CANCELLED
    assert _used(ctx, screen) == 0
    assert ctx["api"].post(f"/api/quotes/{quote['id']}/invoice", {}).status_code == 409
    assert ctx["api"].delete(f"/api/quotes/{quote['id']}").status_code == 409


def test_un_avoir_simple_garde_la_commande(ctx, screen):
    quote = _accepted(ctx, screen)
    invoice = ctx["api"].post(f"/api/quotes/{quote['id']}/invoice", {}).json()["data"]
    r = client_for(ctx["admin"]).post(
        f"/api/invoices/{invoice['id']}/credit-note", {"reason": "Erreur"}
    )
    assert r.status_code == 201, r.content
    assert Quote.objects.get(pk=quote["id"]).status == Quote.Status.ACCEPTED
    assert _used(ctx, screen) == 30


def test_programmer_une_commande_sans_dates(ctx, screen):
    quote = _accepted(ctx, screen)
    QuoteLine.objects.filter(quote_id=quote["id"]).update(
        start_date=None, end_date=None, ad_break=None
    )
    rundown = ctx["api"].get(f"/api/rundown?date={ctx['start'].isoformat()}").json()["data"]
    assert [u["reference"] for u in rundown["unscheduled"]] == [quote["reference"]]
    line = {
        "id": quote["lines"][0]["id"],
        "startDate": ctx["start"].isoformat(),
        "endDate": ctx["end"].isoformat(),
        "adBreakId": str(screen.id),
    }
    r = ctx["api"].put(f"/api/quotes/{quote['id']}/schedule", {"lines": [line]})
    assert r.status_code == 200, r.content
    assert r.json()["data"]["status"] == "ACCEPTED"
    rundown = ctx["api"].get(f"/api/rundown?date={ctx['start'].isoformat()}").json()["data"]
    row = rundown["channels"][0]["breaks"][0]
    assert row["usedS"] == 30 and row["spots"][0]["reference"] == quote["reference"]
    assert rundown["unscheduled"] == []


def test_programmation_refusee_si_ecran_complet(ctx, screen):
    _accepted(ctx, screen)
    other = _accepted_without_dates(ctx)
    line = {
        "id": other["lines"][0]["id"],
        "startDate": ctx["start"].isoformat(),
        "endDate": ctx["end"].isoformat(),
        "adBreakId": str(screen.id),
    }
    r = ctx["api"].put(f"/api/quotes/{other['id']}/schedule", {"lines": [line]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "SLOT_FULL"
    assert QuoteLine.objects.get(pk=line["id"]).start_date is None


def _accepted_without_dates(ctx):
    line = {"formatId": str(ctx["fmt_a"].id), "daypart": "PRIME", "channel": "GTV1", "quantity": 2}
    r = ctx["api"].post(
        "/api/quotes", {"clientId": str(ctx["client"].id), "subject": "Sans dates", "lines": [line]}
    )
    quote = r.json()["data"]
    # commande ancienne, acceptée avant que les dates ne soient exigées
    Quote.objects.filter(pk=quote["id"]).update(status=Quote.Status.ACCEPTED)
    return quote


def test_conducteur_options_et_confidentialite(ctx, screen):
    quote = _with_screen(ctx, screen)
    assert _send(ctx["api"], quote).status_code == 200
    url = f"/api/rundown?date={ctx['start'].isoformat()}"
    assert ctx["api"].get(url).json()["data"]["channels"][0]["breaks"][0]["spots"] == []
    spot = ctx["api"].get(url + "&options=1").json()["data"]["channels"][0]["breaks"][0]["spots"][0]
    assert spot["firm"] is False and spot["clientName"]
    other = client_for(create_user(Role.COMMERCIAL))
    spot = other.get(url + "&options=1").json()["data"]["channels"][0]["breaks"][0]["spots"][0]
    assert spot["clientName"] is None and spot["reference"] is None
