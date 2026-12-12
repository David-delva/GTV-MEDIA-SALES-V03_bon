import threading
from datetime import date

import pytest
from django.db import connection
from django.utils import timezone

from accounts.models import Role
from core.models import AuditLog
from core.tests.factories import (
    client_for,
    create_client,
    create_project,
    create_user,
    setup_catalog,
)
from projects.models import Project

pytestmark = pytest.mark.django_db


@pytest.fixture
def ctx():
    admin = create_user(Role.ADMIN)
    c = setup_catalog(admin)
    c["admin"] = admin
    c["alice"] = create_user(Role.COMMERCIAL)
    c["bob"] = create_user(Role.COMMERCIAL)
    c["viewer"] = create_user(Role.DG)
    c["client"] = create_client("ACME", sector="BANQUE")
    return c


def payload(ctx, **over):
    return {"title": "Campagne Noël", "clientId": str(ctx["client"].id), **over}


# ── création ─────────────────────────────────────────────────────────────────
def test_creation_reference_grille_par_defaut_et_proprietaire(ctx):
    r = client_for(ctx["alice"]).post(
        "/api/projects",
        payload(ctx, campaignStart="2026-12-01", campaignEnd="2026-12-31", budgetTarget=5000000),
    )
    assert r.status_code == 201
    p = Project.objects.get(pk=r.json()["data"]["id"])
    assert p.reference == f"PRJ-{timezone.localdate().year}-0001"
    assert (p.owner, p.rate_card, p.status) == (ctx["alice"], ctx["card"], "DRAFT")
    assert p.budget_target == 5000000
    assert AuditLog.objects.filter(action="PROJECT_CREATED", entity_id=p.id).exists()


def test_references_sequentielles(ctx):
    c = client_for(ctx["alice"])
    refs = [
        Project.objects.get(pk=c.post("/api/projects", payload(ctx)).json()["data"]["id"]).reference
        for _ in range(3)
    ]
    assert [r[-4:] for r in refs] == ["0001", "0002", "0003"]


def test_references_sans_collision_en_concurrence(ctx, transactional_db):
    """Plusieurs threads créent des projets en même temps : aucune référence en double."""
    errors, barrier = [], threading.Barrier(5)

    def worker():
        try:
            barrier.wait()
            r = client_for(ctx["alice"]).post("/api/projects", payload(ctx))
            assert r.status_code == 201, r.content
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            connection.close()

    threads = [threading.Thread(target=worker) for _ in range(5)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors
    refs = list(Project.objects.values_list("reference", flat=True))
    assert len(refs) == len(set(refs)) == 5
    Project.objects.all().delete()


@pytest.mark.parametrize(
    "over",
    [
        {"title": ""},
        {"budgetTarget": -5},
        {"campaignStart": "2026-12-31", "campaignEnd": "2026-12-01"},
        {"clientId": "00000000-0000-0000-0000-000000000000"},
    ],
)
def test_creation_validation(ctx, over):
    r = client_for(ctx["alice"]).post("/api/projects", payload(ctx, **over))
    assert r.status_code == 400 and r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_creation_client_inactif_refuse(ctx):
    inactive = create_client("Vieux", is_active=False)
    r = client_for(ctx["alice"]).post("/api/projects", payload(ctx, clientId=str(inactive.id)))
    assert r.status_code == 400


def test_creation_sans_grille_active(ctx):
    ctx["card"].status, ctx["card"].is_default = "ARCHIVED", False
    ctx["card"].save()
    r = client_for(ctx["alice"]).post("/api/projects", payload(ctx))
    assert r.status_code == 404 and r.json()["error"]["code"] == "NO_ACTIVE_RATE_CARD"


def test_creation_interdite_au_lecteur_et_aux_anonymes(ctx):
    assert client_for(ctx["viewer"]).post("/api/projects", payload(ctx)).status_code == 403
    assert client_for().post("/api/projects", payload(ctx)).status_code == 401


# ── lecture et visibilité ────────────────────────────────────────────────────
def test_visibilite_par_role(ctx):
    pa = create_project(ctx["alice"], ctx["card"], ctx["client"])
    pb = create_project(ctx["bob"], ctx["card"], ctx["client"])
    ids = lambda u: {p["id"] for p in client_for(u).get("/api/projects").json()["data"]}  # noqa: E731
    assert ids(ctx["alice"]) == {str(pa.id)}
    assert ids(ctx["bob"]) == {str(pb.id)}
    assert ids(ctx["admin"]) == ids(ctx["viewer"]) == {str(pa.id), str(pb.id)}
    # un projet d'autrui est introuvable (404), pas interdit
    assert client_for(ctx["alice"]).get(f"/api/projects/{pb.id}").status_code == 404
    assert client_for(ctx["viewer"]).get(f"/api/projects/{pb.id}").status_code == 200


def test_dto_projet(ctx):
    p = create_project(
        ctx["alice"],
        ctx["card"],
        ctx["client"],
        budget_target=1500000,
        campaign_start=date(2026, 12, 1),
    )
    d = client_for(ctx["alice"]).get(f"/api/projects/{p.id}").json()["data"]
    assert d["id"] == str(p.id) and d["clientId"] == str(ctx["client"].id)
    assert d["rateCardId"] == str(ctx["card"].id) and d["budgetTarget"] == 1500000
    assert (
        d["campaignStart"] == "2026-12-01"
        and d["campaignEnd"] is None
        and d["scoringSnapshot"] is None
    )
    assert d["clientName"] == "ACME" and d["ownerId"] == str(ctx["alice"].id)


def test_filtres_de_liste(ctx):
    other = create_client("Autre")
    create_project(
        ctx["alice"], ctx["card"], ctx["client"], title="Lancement Noël", status="SUBMITTED"
    )
    create_project(ctx["alice"], ctx["card"], other, title="Rentrée")
    create_project(ctx["bob"], ctx["card"], ctx["client"], title="Bob")
    get = lambda qs: client_for(ctx["admin"]).get(f"/api/projects?{qs}").json()["data"]  # noqa: E731
    assert [p["title"] for p in get("status=SUBMITTED")] == ["Lancement Noël"]
    assert {p["title"] for p in get(f"clientId={other.id}")} == {"Rentrée"}
    assert {p["title"] for p in get(f"ownerId={ctx['bob'].id}")} == {"Bob"}
    assert {p["title"] for p in get("q=noël")} == {"Lancement Noël"}
    assert client_for(ctx["admin"]).get("/api/projects?status=NIMPORTE").status_code == 400


# ── statut ───────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "start,target,ok",
    [
        ("SUBMITTED", "NEGOTIATION", True),
        ("SUBMITTED", "CLOSED_WON", True),
        ("NEGOTIATION", "CLOSED_LOST", True),
        ("DRAFT", "SUBMITTED", False),
        ("DRAFT", "CLOSED_WON", False),
        ("NEGOTIATION", "SUBMITTED", False),
        ("CLOSED_WON", "NEGOTIATION", False),
        ("SUBMITTED", "DRAFT", False),
    ],
)
def test_matrice_des_transitions(ctx, start, target, ok):
    p = create_project(ctx["alice"], ctx["card"], ctx["client"], status=start)
    r = client_for(ctx["alice"]).patch(f"/api/projects/{p.id}/status", {"status": target})
    if ok:
        assert r.status_code == 200 and r.json()["data"] == {"id": str(p.id), "status": target}
        log = AuditLog.objects.get(action="PROJECT_STATUS_CHANGED")
        assert (log.before, log.after) == ({"status": start}, {"status": target})
    else:
        assert r.status_code == 409 and r.json()["error"]["code"] == "INVALID_TRANSITION"
        p.refresh_from_db()
        assert p.status == start


def test_statut_droits(ctx):
    p = create_project(ctx["alice"], ctx["card"], ctx["client"], status="SUBMITTED")
    url = f"/api/projects/{p.id}/status"
    assert client_for(ctx["viewer"]).patch(url, {"status": "NEGOTIATION"}).status_code == 403
    assert client_for(ctx["bob"]).patch(url, {"status": "NEGOTIATION"}).status_code == 404
    assert client_for(ctx["admin"]).patch(url, {"status": "NEGOTIATION"}).status_code == 200
    assert client_for(ctx["alice"]).patch(url, {"status": "bidon"}).status_code == 400


# ── soumission ───────────────────────────────────────────────────────────────
SNAPSHOT = {
    "capturedAt": "2026-11-27T10:00:00Z",
    "budgetTarget": 5000000,
    "lines": [{"formatId": "abc", "isLocked": False, "scoring": {"missingCriteria": []}}],
    "totals": {"totalGross": 1000000.5},
}


def test_soumission_fige_le_snapshot_et_le_restitue_en_camelcase(ctx):
    p = create_project(ctx["alice"], ctx["card"], ctx["client"])
    r = client_for(ctx["alice"]).post(f"/api/projects/{p.id}/submit", {"scoringSnapshot": SNAPSHOT})
    assert r.status_code == 200 and r.json()["data"] == {"id": str(p.id), "status": "SUBMITTED"}
    d = client_for(ctx["alice"]).get(f"/api/projects/{p.id}").json()["data"]
    assert (
        d["status"] == "SUBMITTED" and d["scoringSnapshot"] == SNAPSHOT
    )  # aller-retour camelCase intact
    assert AuditLog.objects.filter(action="PROJECT_SUBMITTED", entity_id=p.id).exists()


def test_soumission_deux_fois_refusee_et_snapshot_inchange(ctx):
    p = create_project(ctx["alice"], ctx["card"], ctx["client"])
    c = client_for(ctx["alice"])
    assert c.post(f"/api/projects/{p.id}/submit", {"scoringSnapshot": SNAPSHOT}).status_code == 200
    r = c.post(f"/api/projects/{p.id}/submit", {"scoringSnapshot": {"autre": 1}})
    assert r.status_code == 409
    p.refresh_from_db()
    assert p.scoring_snapshot["totals"]["total_gross"] == 1000000.5


@pytest.mark.parametrize("snap", [None, [], {}, "texte", 5])
def test_soumission_snapshot_invalide(ctx, snap):
    p = create_project(ctx["alice"], ctx["card"], ctx["client"])
    r = client_for(ctx["alice"]).post(f"/api/projects/{p.id}/submit", {"scoringSnapshot": snap})
    assert r.status_code == 400


def test_soumission_droits(ctx):
    p = create_project(ctx["alice"], ctx["card"], ctx["client"])
    url = f"/api/projects/{p.id}/submit"
    assert client_for(ctx["viewer"]).post(url, {"scoringSnapshot": SNAPSHOT}).status_code == 403
    assert client_for(ctx["bob"]).post(url, {"scoringSnapshot": SNAPSHOT}).status_code == 404


# ── relances ─────────────────────────────────────────────────────────────────
def test_cycle_de_vie_dune_relance(ctx):
    p = create_project(ctx["alice"], ctx["card"], ctx["client"])
    c = client_for(ctx["alice"])
    base = f"/api/projects/{p.id}/follow-ups"
    r = c.post(base, {"note": "  Rappeler le directeur  ", "dueDate": "2026-12-05"})
    assert r.status_code == 201
    f = r.json()["data"]
    assert f["note"] == "Rappeler le directeur" and f["dueDate"] == "2026-12-05"
    assert (
        f["completedAt"] is None
        and f["authorId"] == str(ctx["alice"].id)
        and f["projectId"] == str(p.id)
    )

    r = c.patch(f"{base}/{f['id']}", {"completed": True})
    assert r.status_code == 200 and r.json()["data"]["completedAt"] is not None
    r = c.patch(
        f"{base}/{f['id']}", {"completed": False, "note": "Nouvelle note", "dueDate": "2026-12-10"}
    )
    d = r.json()["data"]
    assert (d["completedAt"], d["note"], d["dueDate"]) == (None, "Nouvelle note", "2026-12-10")

    assert c.delete(f"{base}/{f['id']}").status_code == 204
    assert c.get(base).json()["data"] == []


def test_relances_ouvertes_en_premier(ctx):
    p = create_project(ctx["alice"], ctx["card"], ctx["client"])
    c = client_for(ctx["alice"])
    base = f"/api/projects/{p.id}/follow-ups"
    ids = {
        n: c.post(base, {"note": n, "dueDate": d}).json()["data"]["id"]
        for n, d in (("tard", "2026-12-20"), ("tot", "2026-12-01"), ("fait", "2026-11-01"))
    }
    c.patch(f"{base}/{ids['fait']}", {"completed": True})
    assert [f["note"] for f in c.get(base).json()["data"]] == ["tot", "tard", "fait"]


@pytest.mark.parametrize(
    "body",
    [
        {"note": "   ", "dueDate": "2026-12-05"},
        {"note": "x" * 2001, "dueDate": "2026-12-05"},
        {"note": "ok"},
        {"note": "ok", "dueDate": "pas-une-date"},
    ],
)
def test_relance_validation(ctx, body):
    p = create_project(ctx["alice"], ctx["card"], ctx["client"])
    assert (
        client_for(ctx["alice"]).post(f"/api/projects/{p.id}/follow-ups", body).status_code == 400
    )


def test_relances_droits(ctx):
    p = create_project(ctx["alice"], ctx["card"], ctx["client"])
    base = f"/api/projects/{p.id}/follow-ups"
    body = {"note": "n", "dueDate": "2026-12-05"}
    assert (
        client_for(ctx["bob"]).get(base).status_code == 404
        and client_for(ctx["bob"]).post(base, body).status_code == 404
    )
    assert client_for(ctx["viewer"]).get(base).status_code == 200
    assert client_for(ctx["viewer"]).post(base, body).status_code == 403
    assert client_for(ctx["admin"]).post(base, body).status_code == 201
