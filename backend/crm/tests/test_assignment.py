"""Portefeuille clients : commercial responsable, historique, réaffectation, notifications."""

import importlib

import pytest
from django.apps import apps

from accounts.models import AccessDelegation, Role
from core.models import AuditLog, Notification
from core.tests.factories import (
    client_for,
    create_client,
    create_project,
    create_user,
    setup_catalog,
)
from crm.models import Client, ClientAssignment
from portal.services import post_message
from quotes.models import Message

pytestmark = pytest.mark.django_db


@pytest.fixture
def ctx():
    admin = create_user(Role.ADMIN)
    c = setup_catalog(admin)
    c["admin"] = admin
    c["alice"] = create_user(Role.COMMERCIAL, name="Alice")
    c["bob"] = create_user(Role.COMMERCIAL, name="Bob")
    c["client"] = create_client("ACME", sector="BANQUE")
    return c


def _sent_to(email, template):
    return Notification.objects.filter(recipient=email, template_code=template).count()


# ── attribution par l'administrateur ─────────────────────────────────────────
def test_admin_attribue_historise_et_notifie(ctx):
    r = client_for(ctx["admin"]).post(
        f"/api/clients/{ctx['client'].id}/assign",
        {"userId": str(ctx["alice"].id), "reason": "Secteur banque"},
        format="json",
    )
    assert r.status_code == 200, r.content
    assert r.json()["data"]["accountManager"] == {"id": str(ctx["alice"].id), "name": "Alice"}
    row = ClientAssignment.objects.get(client=ctx["client"])
    assert (row.previous, row.new, row.assigned_by, row.source, row.reason) == (
        None,
        ctx["alice"],
        ctx["admin"],
        "MANUAL",
        "Secteur banque",
    )
    assert AuditLog.objects.filter(action="CLIENT_ASSIGNED", entity_id=ctx["client"].id).exists()
    assert _sent_to(ctx["alice"].email, "staff_client_assigned") == 1

    history = (
        client_for(ctx["bob"]).get(f"/api/clients/{ctx['client'].id}/assignments").json()["data"]
    )
    assert history[0]["new"]["name"] == "Alice" and history[0]["sourceLabel"] == "Attribution"


def test_attribution_reservee_admin_et_responsable_valide(ctx):
    url = f"/api/clients/{ctx['client'].id}/assign"
    assert (
        client_for(ctx["alice"])
        .post(url, {"userId": str(ctx["alice"].id)}, format="json")
        .status_code
        == 403
    )
    dg = create_user(Role.DG)
    assert (
        client_for(ctx["admin"]).post(url, {"userId": str(dg.id)}, format="json").status_code == 404
    )
    ctx["bob"].is_active = False
    ctx["bob"].save(update_fields=["is_active"])
    assert (
        client_for(ctx["admin"])
        .post(url, {"userId": str(ctx["bob"].id)}, format="json")
        .status_code
        == 404
    )


def test_admin_retire_le_responsable(ctx):
    Client.objects.filter(pk=ctx["client"].pk).update(account_manager=ctx["alice"])
    r = client_for(ctx["admin"]).post(
        f"/api/clients/{ctx['client'].id}/assign", {"userId": None}, format="json"
    )
    assert r.status_code == 200 and r.json()["data"]["accountManager"] is None


# ── prise en charge par un commercial ────────────────────────────────────────
def test_prise_en_charge_d_un_client_libre_puis_refus_pour_un_collegue(ctx):
    url = f"/api/clients/{ctx['client'].id}/claim"
    assert client_for(ctx["alice"]).post(url).status_code == 200
    ctx["client"].refresh_from_db()
    assert ctx["client"].account_manager == ctx["alice"]
    r = client_for(ctx["bob"]).post(url)
    assert r.status_code == 409 and r.json()["error"]["code"] == "CLIENT_ALREADY_ASSIGNED"
    assert client_for(ctx["alice"]).post(url).status_code == 200  # idempotent pour le responsable


# ── attribution automatique ──────────────────────────────────────────────────
def test_le_commercial_qui_cree_la_fiche_en_devient_responsable(ctx):
    r = client_for(ctx["alice"]).post("/api/clients", {"name": "Nouveau"}, format="json")
    assert r.status_code == 201
    assert Client.objects.get(name="Nouveau").account_manager == ctx["alice"]
    assert ClientAssignment.objects.get(client__name="Nouveau").source == "AUTO"


def test_premier_dossier_attribue_le_client_puis_previent_le_responsable(ctx):
    payload = {"title": "Campagne", "clientId": str(ctx["client"].id)}
    assert client_for(ctx["alice"]).post("/api/projects", payload, format="json").status_code == 201
    ctx["client"].refresh_from_db()
    assert ctx["client"].account_manager == ctx["alice"]
    assert _sent_to(ctx["alice"].email, "staff_foreign_project") == 0

    assert client_for(ctx["bob"]).post("/api/projects", payload, format="json").status_code == 201
    ctx["client"].refresh_from_db()
    assert ctx["client"].account_manager == ctx["alice"]  # pas de changement de responsable
    assert _sent_to(ctx["alice"].email, "staff_foreign_project") == 1


def test_un_admin_qui_cree_un_dossier_ne_devient_pas_responsable(ctx):
    payload = {"title": "Campagne", "clientId": str(ctx["client"].id)}
    assert client_for(ctx["admin"]).post("/api/projects", payload, format="json").status_code == 201
    ctx["client"].refresh_from_db()
    assert ctx["client"].account_manager is None


# ── filtres de liste ─────────────────────────────────────────────────────────
def test_filtres_mes_clients_sans_responsable_et_delegation(ctx):
    from datetime import timedelta

    from django.utils import timezone

    other = create_client("Autre")
    create_client("Libre")
    Client.objects.filter(pk=ctx["client"].pk).update(account_manager=ctx["alice"])
    Client.objects.filter(pk=other.pk).update(account_manager=ctx["bob"])

    def names(user, manager):
        return [
            c["name"]
            for c in client_for(user).get(f"/api/clients?manager={manager}").json()["data"]
        ]

    assert names(ctx["alice"], "me") == ["ACME"]
    assert names(ctx["alice"], "none") == ["Libre"]
    assert names(ctx["alice"], str(ctx["bob"].id)) == ["Autre"]
    assert (
        len(client_for(ctx["alice"]).get("/api/clients").json()["data"]) == 3
    )  # toute la base reste visible
    AccessDelegation.objects.create(
        grantor=ctx["bob"], delegate=ctx["alice"], expires_at=timezone.now() + timedelta(days=1)
    )
    assert names(ctx["alice"], "me") == ["ACME", "Autre"]
    assert client_for(ctx["alice"]).get("/api/clients?manager=xyz").status_code == 400


def test_liste_des_responsables_possibles(ctx):
    Client.objects.filter(pk=ctx["client"].pk).update(account_manager=ctx["alice"])
    rows = client_for(ctx["bob"]).get("/api/clients/account-managers").json()["data"]
    counts = {r["name"]: r["clientCount"] for r in rows}
    assert counts["Alice"] == 1 and counts["Bob"] == 0
    assert all(r["role"] in ("ADMIN", "COMMERCIAL") for r in rows)


# ── réaffectation groupée et départ d'un commercial ──────────────────────────
def test_reaffectation_groupee_puis_desactivation(ctx):
    second = create_client("Beta")
    Client.objects.filter(pk__in=[ctx["client"].pk, second.pk]).update(account_manager=ctx["alice"])
    admin = client_for(ctx["admin"])

    r = admin.patch(
        f"/api/admin/users/{ctx['alice'].id}/active", {"isActive": False}, format="json"
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "USER_HAS_CLIENTS"
    r = admin.patch(f"/api/admin/users/{ctx['alice'].id}", {"role": "DG"}, format="json")
    assert r.status_code == 409

    r = admin.post(
        "/api/admin/clients/reassign",
        {"fromUserId": str(ctx["alice"].id), "toUserId": str(ctx["bob"].id), "reason": "Départ"},
        format="json",
    )
    assert r.status_code == 200 and r.json()["data"]["moved"] == 2
    assert set(
        Client.objects.filter(account_manager=ctx["bob"]).values_list("name", flat=True)
    ) == {"ACME", "Beta"}
    assert ClientAssignment.objects.filter(source="BULK").count() == 2
    assert _sent_to(ctx["bob"].email, "staff_clients_reassigned") == 1

    assert (
        admin.patch(
            f"/api/admin/users/{ctx['alice'].id}/active", {"isActive": False}, format="json"
        ).status_code
        == 200
    )


def test_reaffectation_d_une_selection_et_controles(ctx):
    second = create_client("Beta")
    Client.objects.filter(pk__in=[ctx["client"].pk, second.pk]).update(account_manager=ctx["alice"])
    body = {
        "fromUserId": str(ctx["alice"].id),
        "toUserId": str(ctx["bob"].id),
        "clientIds": [str(second.id)],
    }
    assert (
        client_for(ctx["alice"])
        .post("/api/admin/clients/reassign", body, format="json")
        .status_code
        == 403
    )
    r = client_for(ctx["admin"]).post("/api/admin/clients/reassign", body, format="json")
    assert r.json()["data"]["moved"] == 1
    body["toUserId"] = body["fromUserId"]
    assert (
        client_for(ctx["admin"])
        .post("/api/admin/clients/reassign", body, format="json")
        .status_code
        == 400
    )


# ── messages de l'espace client ──────────────────────────────────────────────
def test_un_message_client_previent_seulement_le_responsable(ctx):
    create_project(ctx["bob"], ctx["card"], client=ctx["client"])
    post_message(ctx["client"], "Bonjour", author_type=Message.AuthorType.PROSPECT)
    assert (
        _sent_to(ctx["bob"].email, "staff_new_message") == 1
    )  # sans responsable : propriétaires des dossiers

    Client.objects.filter(pk=ctx["client"].pk).update(account_manager=ctx["alice"])
    ctx["client"].refresh_from_db()
    post_message(ctx["client"], "Relance", author_type=Message.AuthorType.PROSPECT)
    assert _sent_to(ctx["alice"].email, "staff_new_message") == 1
    assert _sent_to(ctx["bob"].email, "staff_new_message") == 1


# ── reprise de l'existant ────────────────────────────────────────────────────
def test_reprise_responsable_du_dernier_dossier(ctx):
    create_project(ctx["alice"], ctx["card"], client=ctx["client"])
    create_project(ctx["bob"], ctx["card"], client=ctx["client"])
    sans_dossier = create_client("Vide")
    migration = importlib.import_module("crm.migrations.0008_backfill_account_manager")
    migration.backfill(apps, None)
    ctx["client"].refresh_from_db()
    sans_dossier.refresh_from_db()
    assert ctx["client"].account_manager == ctx["bob"]
    assert sans_dossier.account_manager is None
    assert ClientAssignment.objects.get(client=ctx["client"]).source == "BACKFILL"


def test_statistiques_des_portefeuilles_reservees_a_la_direction(ctx):
    Client.objects.filter(pk=ctx["client"].pk).update(account_manager=ctx["alice"])
    create_client("Orphelin")
    rows = client_for(ctx["admin"]).get("/api/clients/account-managers?stats=1").json()["data"]
    by_name = {r["name"]: r for r in rows}
    assert by_name["Alice"]["clientCount"] == 1 and "invoicedYear" in by_name["Alice"]
    assert (
        by_name["Sans responsable"]["id"] is None
        and by_name["Sans responsable"]["clientCount"] == 1
    )
    assert "Bob" not in by_name  # portefeuille vide : masqué des statistiques
    rows = client_for(ctx["bob"]).get("/api/clients/account-managers?stats=1").json()["data"]
    assert all("invoicedYear" not in r for r in rows)
