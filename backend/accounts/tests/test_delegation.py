"""Partage d'accès entre commerciaux : durée limitée, lecture seule par défaut, révocable, journalisé."""

from datetime import timedelta

import pytest
from django.utils import timezone

from accounts.models import AccessDelegation, Role
from core.models import AuditLog
from core.tests.factories import client_for, create_project, create_rate_card, create_user

pytestmark = pytest.mark.django_db
PASSWORD = "motdepasse-de-test"


@pytest.fixture
def ctx():
    admin = create_user(Role.ADMIN)
    alice, bob = create_user(Role.COMMERCIAL), create_user(Role.COMMERCIAL)
    for u in (alice, bob):
        u.set_password(PASSWORD)
        u.save()
    project = create_project(alice, create_rate_card(admin))
    return {
        "alice": alice,
        "bob": bob,
        "project": project,
        "a": client_for(alice),
        "b": client_for(bob),
    }


def _grant(ctx, **over):
    body = {
        "delegateId": str(ctx["bob"].id),
        "durationHours": 4,
        "canWrite": False,
        "password": PASSWORD,
        **over,
    }
    return ctx["a"].post("/api/delegations", body, format="json")


def _bob_sees(ctx) -> bool:
    ids = [p["id"] for p in ctx["b"].get("/api/projects").json()["data"]]
    return str(ctx["project"].id) in ids


def test_sans_partage_le_collegue_ne_voit_rien(ctx):
    assert not _bob_sees(ctx)
    assert ctx["b"].get(f"/api/projects/{ctx['project'].id}").status_code == 404


def test_partage_en_lecture_seule_par_defaut(ctx):
    assert _grant(ctx).status_code == 201
    assert _bob_sees(ctx)
    assert ctx["b"].get(f"/api/projects/{ctx['project'].id}").status_code == 200
    assert (
        ctx["b"]
        .patch(f"/api/projects/{ctx['project'].id}", {"title": "Piraté"}, format="json")
        .status_code
        == 403
    )


def test_partage_avec_droit_de_modification(ctx):
    assert _grant(ctx, canWrite=True).status_code == 201
    r = ctx["b"].patch(
        f"/api/projects/{ctx['project'].id}", {"title": "Titre partagé"}, format="json"
    )
    assert r.status_code == 200, r.content


def test_le_mot_de_passe_est_redemande(ctx):
    assert _grant(ctx, password="mauvais").status_code == 403
    assert not AccessDelegation.objects.exists()


def test_acces_expire_et_revoque(ctx):
    assert _grant(ctx).status_code == 201
    AccessDelegation.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    assert not _bob_sees(ctx)  # expiré

    row_id = _grant(ctx).json()["data"]["id"]
    assert _bob_sees(ctx)
    assert ctx["a"].delete(f"/api/delegations/{row_id}").status_code == 204
    assert not _bob_sees(ctx)  # révoqué


def test_le_collegue_peut_renoncer_mais_pas_un_tiers(ctx):
    row_id = _grant(ctx).json()["data"]["id"]
    third = client_for(create_user(Role.COMMERCIAL))
    assert third.delete(f"/api/delegations/{row_id}").status_code == 404
    assert ctx["b"].delete(f"/api/delegations/{row_id}").status_code == 204
    assert not _bob_sees(ctx)


def test_la_delegation_n_est_pas_transitive(ctx):
    carol = create_user(Role.COMMERCIAL)
    _grant(ctx)  # Alice -> Bob
    body = {
        "delegateId": str(carol.id),
        "durationHours": 4,
        "canWrite": False,
        "password": PASSWORD,
    }
    assert (
        ctx["b"].post("/api/delegations", body, format="json").status_code == 201
    )  # Bob partage SES dossiers
    carol_api = client_for(carol)
    assert str(ctx["project"].id) not in [
        p["id"] for p in carol_api.get("/api/projects").json()["data"]
    ]


def test_limites_et_audit(ctx):
    assert _grant(ctx, durationHours=24 * 30).status_code == 400
    assert _grant(ctx, delegateId=str(ctx["alice"].id)).status_code in (400, 404)
    assert _grant(ctx).status_code == 201
    assert AuditLog.objects.filter(action="DELEGATION_GRANTED", user=ctx["alice"]).exists()
    listed = ctx["a"].get("/api/delegations").json()["data"]
    assert len(listed["given"]) == 1 and listed["received"] == []
    assert len(ctx["b"].get("/api/delegations").json()["data"]["received"]) == 1


def test_un_compte_desactive_perd_l_acces_recu(ctx):
    _grant(ctx)
    ctx["alice"].is_active = False
    ctx["alice"].save()
    assert not _bob_sees(ctx)
