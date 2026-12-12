# backend/api/tests/test_public_api.py
"""Tests de l'espace visiteur public (L1 à L4) et de la boîte de réception (L5, L6)."""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Role
from core.models import AuditLog, Notification, Setting
from core.tests.factories import (
    client_for,
    create_format,
    create_line,
    create_rate_card,
    create_user,
    setup_catalog,
)
from crm.models import Advertiser, Client, Contact
from quotes.models import QuoteRequest, TrackingToken
from quotes.services import hash_token

pytestmark = pytest.mark.django_db


@pytest.fixture
def ctx():
    admin = create_user(Role.ADMIN)
    c = setup_catalog(admin)
    c["admin"] = admin
    return c


def submission(ctx, **over):
    body = {
        "rateCardId": str(ctx["card"].id),
        "brief": {
            "objective": "NOTORIETE",
            "targetSegment": "FEMMES_25_49",
            "budgetHT": 5000000.5,
            "periodStart": "2026-12-01",
            "periodEnd": "2026-12-31",
            "sectorCode": "BANQUE",
        },
        "contact": {
            "companyName": "ACME SA",
            "fullName": "Awa Mbala",
            "email": "awa@acme.ga",
            "phone": "+24101020304",
            "city": "Libreville",
            "consentMarketing": True,
        },
        "selections": [
            {
                "formatId": str(ctx["fmt_a"].id),
                "daypart": "PRIME",
                "channel": "GTV1",
                "quantity": 10,
            },
            {"formatId": str(ctx["fmt_b"].id), "daypart": "DAY", "channel": "GTV1", "quantity": 4},
        ],
        "message": "Bonjour",
    }
    body.update(over)
    return body


def submit(ctx, client=None, **over):
    return (client or client_for()).post("/api/public/quote-requests", submission(ctx, **over))


# ── L1 catalogue ─────────────────────────────────────────────────────────────
def test_catalogue_public_anonyme_sans_remise_maximale(ctx):
    r = client_for().get("/api/public/catalog")
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["rateCard"] == {
        "id": str(ctx["card"].id),
        "name": "Grille 2026",
        "validFrom": "2026-01-01",
    }
    assert d["segments"] == ["FEMMES_25_49"]
    line = next(ln for ln in d["lines"] if ln["formatId"] == str(ctx["fmt_a"].id))
    assert line == {
        "formatId": str(ctx["fmt_a"].id),
        "formatLabel": "Spot 30 s",
        "category": "SPOT",
        "durationSec": 30,
        "imageUrl": None,
        "daypart": "PRIME",
        "channel": "GTV1",
        "grossPrice": 500000.0,
        "currency": "FCFA",
    }
    assert "discountMaxPct" not in r.content.decode()  # donnée commerciale interne


def test_catalogue_sans_grille_active_donne_un_catalogue_vide():
    r = client_for().get("/api/public/catalog")
    assert r.status_code == 200 and r.json()["data"] == {
        "rateCard": None,
        "lines": [],
        "segments": [],
        "limitedSlots": [],
    }


def test_catalogue_ignore_les_formats_inactifs(ctx):
    dead = create_format(is_active=False)
    create_line(ctx["card"], dead, "PRIME", "GTV2")
    ids = {ln["formatId"] for ln in client_for().get("/api/public/catalog").json()["data"]["lines"]}
    assert str(dead.id) not in ids


# ── L2 scoring public ────────────────────────────────────────────────────────
def test_scoring_public(ctx):
    body = {
        "rateCardId": str(ctx["card"].id),
        "targetSegment": "FEMMES_25_49",
        "options": [{"formatId": str(ctx["fmt_a"].id), "daypart": "PRIME", "channel": "GTV1"}],
    }
    r = client_for().post("/api/public/scoring/batch", body)
    assert r.status_code == 206 and r.json()["data"][0]["scoring"]["score"] == 63.1
    r = client_for().post("/api/public/scoring/batch", {**body, "targetSegment": None})
    assert r.json()["data"][0]["scoring"]["mode"] == "DÉGRADÉ_TOTAL"


def test_scoring_public_exige_une_grille_active(ctx):
    draft = create_rate_card(ctx["admin"], status="DRAFT")
    opt = [{"formatId": str(ctx["fmt_a"].id), "daypart": "PRIME", "channel": "GTV1"}]
    assert (
        client_for()
        .post("/api/public/scoring/batch", {"rateCardId": str(draft.id), "options": opt})
        .status_code
        == 404
    )
    assert client_for().post("/api/public/scoring/batch", {"options": opt}).status_code == 400


def test_scoring_public_limite_de_debit(ctx, settings):
    body = {"rateCardId": str(ctx["card"].id), "options": []}
    codes = [client_for().post("/api/public/scoring/batch", body).status_code for _ in range(61)]
    assert codes[:60] == [200] * 60 and codes[60] == 429


# ── L3 création ──────────────────────────────────────────────────────────────
def test_creation_complete(ctx, django_capture_on_commit_callbacks, mailoutbox):
    with django_capture_on_commit_callbacks(execute=True):
        r = submit(ctx)
    assert r.status_code == 201
    data = r.json()["data"]
    assert set(data) == {"reference", "trackingToken"}
    assert data["reference"].startswith("DEM-") and data["reference"].endswith("-0001")
    token = data["trackingToken"]

    qr = QuoteRequest.objects.get(reference=data["reference"])
    assert (qr.project, qr.status, qr.rate_card) == (None, "SOUMISE", ctx["card"])
    assert qr.submitted_at is not None and qr.objective == "NOTORIETE" and qr.message == "Bonjour"
    adv, contact = Advertiser.objects.get(), Contact.objects.get()
    assert (adv.company_name, adv.sector_code, adv.city) == ("ACME SA", "BANQUE", "Libreville")
    assert (contact.email, contact.consent_marketing, contact.advertiser) == (
        "awa@acme.ga",
        True,
        adv,
    )
    # Découplage visiteur/CRM : la fiche entreprise n'est créée qu'à la qualification.
    assert Client.objects.count() == 0 and qr.advertiser.client_id is None

    # prix et libellés viennent de la GRILLE, calculés côté serveur
    plan = {p["format_id"]: p for p in qr.plan_snapshot["plan"]}
    pa = plan[str(ctx["fmt_a"].id)]
    assert (pa["gross_price_unit"], pa["gross_total"], pa["format_label"]) == (
        "500000.00",
        "5000000.00",
        "Spot 30 s",
    )

    # jeton : 256 bits, seul le hachage est stocké
    assert len(token) >= 43
    tt = TrackingToken.objects.get(subject_type="quote_request")
    assert tt.token_hash == hash_token(token) and token not in tt.token_hash
    assert (tt.subject_type, tt.subject_id, tt.use_count) == ("quote_request", qr.id, 0)
    assert timezone.now() + timedelta(days=29) < tt.expires_at < timezone.now() + timedelta(days=31)

    # accusé de réception : le jeton n'est stocké nulle part en clair, mais l'e-mail contient le lien
    n = Notification.objects.get(template_code="visitor_request_received")
    assert n.status == "SENT" and n.recipient == "awa@acme.ga" and token not in str(n.payload)
    # Un seul accusé de réception : pas d'e-mail « espace client » avant la qualification.
    assert len(mailoutbox) == 1 and f"/demande/{token}" in mailoutbox[0].body
    assert qr.reference in mailoutbox[0].subject
    assert token not in str(qr.campaign_brief) + str(qr.plan_snapshot)


def test_creation_sans_selection_est_acceptee(ctx):
    r = submit(ctx, rateCardId=None, selections=[])
    assert r.status_code == 201
    qr = QuoteRequest.objects.get()
    assert qr.rate_card is None and qr.plan_snapshot["plan"] == []


def test_references_sequentielles_des_demandes(ctx):
    refs = [submit(ctx, client=APIClient()).json()["data"]["reference"][-4:] for _ in range(3)]
    assert refs == ["0001", "0002", "0003"]


def test_un_echec_denvoi_ne_bloque_pas_la_demande(
    ctx, django_capture_on_commit_callbacks, monkeypatch
):
    def boom(*a, **k):
        raise OSError("SMTP injoignable")

    monkeypatch.setattr("quotes.notifications.send_mail", boom)
    with django_capture_on_commit_callbacks(execute=True):
        r = submit(ctx)
    assert r.status_code == 201
    n = Notification.objects.get(template_code="visitor_request_received")
    assert n.status == "FAILED" and "SMTP injoignable" in n.error


@pytest.mark.parametrize(
    "mutate",
    [
        lambda b: b["brief"].pop("objective"),
        lambda b: b["brief"].update(objective=""),
        lambda b: b["brief"].update(budgetHT=-1),
        lambda b: b["brief"].update(periodStart="2026-12-31", periodEnd="2026-12-01"),
        lambda b: b["contact"].update(email="pas-un-email"),
        lambda b: b["contact"].update(companyName=" "),
        lambda b: b["contact"].update(fullName="x" * 151),
        lambda b: b["contact"].update(phone="1" * 31),
        lambda b: b["selections"][0].update(quantity=0),
        lambda b: b["selections"][0].update(quantity=100_001),
        lambda b: b["selections"][0].update(quantity=1.5),
        lambda b: b["selections"][0].update(daypart="MATIN"),
        lambda b: b["selections"].append(dict(b["selections"][0])),  # doublon
        lambda b: b.update(rateCardId=None),  # sélections sans grille
        lambda b: b.update(message="x" * 5001),
        lambda b: b.pop("contact"),
    ],
)
def test_validation_stricte(ctx, mutate):
    body = submission(ctx)
    mutate(body)
    r = client_for().post("/api/public/quote-requests", body)
    assert r.status_code == 400 and r.json()["error"]["code"] == "VALIDATION_ERROR"
    assert not QuoteRequest.objects.exists() and not Advertiser.objects.exists()


def test_secteur_interdit_via_setting(ctx):
    # la migration 0002 crée déjà la clé (liste vide) : on la met à jour
    Setting.objects.update_or_create(
        key="forbidden_sectors", defaults={"value": ["TABAC", "Armes"]}
    )
    r = submit(ctx, brief={**submission(ctx)["brief"], "sectorCode": "armes"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "FORBIDDEN_SECTOR"
    assert not Advertiser.objects.exists()
    assert submit(ctx).status_code == 201  # BANQUE reste permis


def test_option_absente_de_la_grille_refusee_sans_rien_creer(ctx):
    other = create_format()
    sel = [{"formatId": str(other.id), "daypart": "PRIME", "channel": "GTV1", "quantity": 1}]
    r = submit(ctx, selections=sel)
    assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_SELECTION"
    assert (
        not QuoteRequest.objects.exists() and not Advertiser.objects.exists()
    )  # transaction annulée


def test_grille_non_active_refusee(ctx):
    draft = create_rate_card(ctx["admin"], status="DRAFT")
    r = submit(ctx, rateCardId=str(draft.id))
    assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_RATE_CARD"


def test_limite_de_debit_des_demandes(ctx):
    codes = [submit(ctx, client=APIClient()).status_code for _ in range(6)]
    assert codes == [201] * 5 + [429]


def test_csrf_visiteur_anonyme_sans_jeton_est_accepte(ctx):
    """Documenté (L3) : une requête anonyme n'a pas à fournir de jeton CSRF."""
    c = APIClient(enforce_csrf_checks=True)
    assert submit(ctx, client=c).status_code == 201


def test_cookie_de_session_ignore_la_demande_reste_anonyme(ctx):
    """Un commercial connecté qui soumet via une page tierce : sa session n'est pas lue."""
    staff = create_user(Role.COMMERCIAL)
    c = APIClient(enforce_csrf_checks=True)
    c.force_login(staff)
    r = submit(ctx, client=c)
    assert r.status_code == 201
    assert not AuditLog.objects.filter(user=staff).exists()
    assert QuoteRequest.objects.get().assigned_to is None


# ── L4 suivi par jeton ───────────────────────────────────────────────────────
def test_suivi_par_jeton_contrat_complet(ctx):
    token = submit(ctx).json()["data"]["trackingToken"]
    r = client_for().get(f"/api/public/quote-requests/{token}")
    assert r.status_code == 200 and "no-store" in r["Cache-Control"]
    d = r.json()["data"]
    assert set(d) == {"reference", "status", "submittedAt", "brief", "plan", "portalAccess"}
    assert d["status"] == "SOUMISE" and d["portalAccess"] == "none"
    # budgetHT fait l'aller-retour (acronyme : stocké budget_ht, restitué budgetHT)
    assert d["brief"] == {
        "objective": "NOTORIETE",
        "targetSegment": "FEMMES_25_49",
        "budgetHT": 5000000.5,
        "periodStart": "2026-12-01",
        "periodEnd": "2026-12-31",
        "sectorCode": "BANQUE",
    }
    spot = next(p for p in d["plan"] if p["formatLabel"] == "Spot 30 s")
    assert spot == {
        "formatId": str(ctx["fmt_a"].id),
        "formatLabel": "Spot 30 s",
        "daypart": "PRIME",
        "channel": "GTV1",
        "quantity": 10,
        "grossPriceUnit": 500000.0,
        "grossTotal": 5000000.0,
        "currency": "FCFA",
    }
    for private in ("email", "phone", "fullName", "companyName", "message"):
        assert private not in d  # rien de personnel n'est exposé


def test_suivi_etat_de_l_espace_client_du_demandeur(
    ctx, mailoutbox, django_capture_on_commit_callbacks
):
    from portal.tests.helpers import portal_member

    with django_capture_on_commit_callbacks(execute=True):
        ref = submit(ctx).json()["data"]
    track = lambda: (
        client_for().get(f"/api/public/quote-requests/{ref['trackingToken']}").json()["data"]
    )  # noqa: E731
    received = next(m for m in mailoutbox if ref["reference"] in m.subject)
    assert "invitation" in received.body  # l'accusé annonce l'ouverture de l'espace client
    assert track()["portalAccess"] == "none"
    seller = create_user(Role.COMMERCIAL)
    r = client_for(seller).post(f"/api/visitor/quote-requests/{ref['reference']}/convert", {})
    assert r.status_code == 201 and r.json()["data"]["requesterAccess"] == "invited"
    assert track()["portalAccess"] == "invited"
    portal_member(
        Client.objects.get(name="ACME SA"), "awa@acme.ga"
    )  # le demandeur active son compte
    assert track()["portalAccess"] == "active"


def test_suivi_incremente_use_count_et_last_used_at(ctx):
    token = submit(ctx).json()["data"]["trackingToken"]
    for _ in range(3):
        client_for().get(f"/api/public/quote-requests/{token}")
    tt = TrackingToken.objects.get(subject_type="quote_request")
    assert tt.use_count == 3 and tt.last_used_at is not None


def test_suivi_le_statut_courant_est_restitue(ctx):
    ref = submit(ctx).json()["data"]
    QuoteRequest.objects.filter(reference=ref["reference"]).update(status="DEVIS_ENVOYE")
    assert (
        client_for()
        .get(f"/api/public/quote-requests/{ref['trackingToken']}")
        .json()["data"]["status"]
        == "DEVIS_ENVOYE"
    )


@pytest.mark.parametrize("case", ["inconnu", "expire", "revoque", "supprime", "trop_long"])
def test_suivi_refuse_avec_une_reponse_uniforme(ctx, case):
    token = submit(ctx).json()["data"]["trackingToken"]
    tt = TrackingToken.objects.get(subject_type="quote_request")
    if case == "inconnu":
        token = "x" * 43
    elif case == "expire":
        tt.expires_at = timezone.now() - timedelta(seconds=1)
        tt.save()
    elif case == "revoque":
        tt.revoked_at = timezone.now()
        tt.save()
    elif case == "supprime":
        QuoteRequest.objects.update(deleted_at=timezone.now())
    elif case == "trop_long":
        token = "x" * 500
    r = client_for().get(f"/api/public/quote-requests/{token}")
    assert r.status_code == 404 and r.json() == {
        "error": {"code": "NOT_FOUND", "message": "Ressource introuvable"}
    }
    assert TrackingToken.objects.get(subject_type="quote_request").use_count == 0


def test_suivi_limite_de_debit(ctx):
    codes = [client_for().get("/api/public/quote-requests/inconnu").status_code for _ in range(121)]
    assert codes[:120] == [404] * 120 and codes[120] == 429


# ── L5 / L6 boîte de réception ───────────────────────────────────────────────
@pytest.fixture
def inbox(ctx):
    refs = []
    for company, status in (
        ("ACME SA", "SOUMISE"),
        ("Beta SARL", "EN_QUALIFICATION"),
        ("Gamma", "CLOS"),
    ):
        body = submission(ctx)
        body["contact"] = {
            **body["contact"],
            "companyName": company,
            "email": f"{company[:4].lower().strip()}@x.ga",
        }
        ref = client_for().post("/api/public/quote-requests", body).json()["data"]["reference"]
        QuoteRequest.objects.filter(reference=ref).update(status=status)
        refs.append(ref)
    return refs


def test_boite_de_reception_contrat(ctx, inbox):
    r = client_for(create_user(Role.COMMERCIAL)).get("/api/visitor/quote-requests")
    assert r.status_code == 200
    items = r.json()["data"]
    assert [i["reference"] for i in items] == list(reversed(inbox))  # plus récent d'abord
    i = next(x for x in items if x["companyName"] == "ACME SA")
    assert {
        "reference",
        "status",
        "submittedAt",
        "brief",
        "plan",
        "objective",
        "companyName",
        "fullName",
        "email",
        "phone",
    } <= set(i)
    assert (i["fullName"], i["phone"], i["objective"]) == ("Awa Mbala", "+24101020304", "NOTORIETE")


def test_boite_de_reception_filtres(ctx, inbox):
    c = client_for(create_user(Role.ADMIN))
    names = lambda qs: {
        i["companyName"] for i in c.get(f"/api/visitor/quote-requests?{qs}").json()["data"]
    }  # noqa: E731
    assert names("status=CLOS") == {"Gamma"}
    assert names("q=beta") == {"Beta SARL"}
    assert names("q=acme@x.ga") == names("q=ACME SA") == {"ACME SA"}
    assert names(f"q={inbox[0]}") == {"ACME SA"}
    today = timezone.localdate().isoformat()
    assert len(names(f"submittedFrom={today}&submittedTo={today}")) == 3
    assert names("submittedTo=2000-01-01") == set()
    assert c.get("/api/visitor/quote-requests?status=BIDON").status_code == 400


def test_boite_de_reception_exclut_les_demandes_supprimees(ctx, inbox):
    QuoteRequest.objects.filter(reference=inbox[0]).update(deleted_at=timezone.now())
    items = client_for(create_user(Role.ADMIN)).get("/api/visitor/quote-requests").json()["data"]
    assert inbox[0] not in {i["reference"] for i in items}


def test_boite_de_reception_modifiable_par_le_personnel_commercial_seulement(ctx, inbox):
    assert client_for().get("/api/visitor/quote-requests").status_code == 401
    viewer = client_for(create_user(Role.DG))  # le DG consulte les demandes, sans les modifier
    assert viewer.get("/api/visitor/quote-requests").status_code == 200
    assert viewer.delete(f"/api/visitor/quote-requests/{inbox[0]}").status_code == 403
    assert (
        viewer.patch(
            f"/api/visitor/quote-requests/{inbox[0]}/status", {"status": "CLOS"}
        ).status_code
        == 403
    )


def test_changement_de_statut_audite(ctx, inbox):
    user = create_user(Role.COMMERCIAL)
    r = client_for(user).patch(
        f"/api/visitor/quote-requests/{inbox[0]}/status", {"status": "ACCUSE_RECU"}
    )
    assert r.status_code == 200 and r.json()["data"] == {
        "reference": inbox[0],
        "status": "ACCUSE_RECU",
    }
    log = AuditLog.objects.get(action="VISITOR_REQUEST_STATUS_CHANGED")
    assert (log.user, log.before, log.after) == (
        user,
        {"status": "SOUMISE"},
        {"status": "ACCUSE_RECU"},
    )
    # le visiteur voit le nouveau statut
    token_row = TrackingToken.objects.get(
        subject_id=QuoteRequest.objects.get(reference=inbox[0]).id
    )
    assert token_row.use_count == 0


@pytest.mark.parametrize("bad", ["SOUMISE", "BROUILLON", "BIDON", "", None])
def test_changement_de_statut_valeurs_refusees(ctx, inbox, bad):
    r = client_for(create_user(Role.ADMIN)).patch(
        f"/api/visitor/quote-requests/{inbox[0]}/status", {"status": bad}
    )
    assert r.status_code == 400


def test_changement_de_statut_demande_inconnue(ctx):
    r = client_for(create_user(Role.ADMIN)).patch(
        "/api/visitor/quote-requests/DEM-2000-0001/status", {"status": "CLOS"}
    )
    assert r.status_code == 404


def test_routes_authentifiees_exigent_le_csrf(ctx, inbox):
    """À l'inverse des routes publiques : une requête portée par la session exige le jeton."""
    user = create_user(Role.COMMERCIAL)
    c = APIClient(enforce_csrf_checks=True)
    c.force_login(user)
    r = c.patch(f"/api/visitor/quote-requests/{inbox[0]}/status", {"status": "CLOS"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "CSRF_FAILED"
