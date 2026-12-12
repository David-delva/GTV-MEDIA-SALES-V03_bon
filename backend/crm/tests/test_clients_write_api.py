"""Création de client par un commercial (POST /api/clients) et modification admin."""

import pytest

from accounts.models import Role
from core.models import AuditLog
from core.tests.factories import client_for, create_client, create_user

pytestmark = pytest.mark.django_db


def test_commercial_cree_un_client_actif():
    c = client_for(create_user(Role.COMMERCIAL))
    r = c.post("/api/clients", {"name": "  Nouvel annonceur ", "sector": " TELECOM "})
    assert r.status_code == 201, r.content
    body = r.json()["data"]
    assert body["name"] == "Nouvel annonceur" and body["sector"] == "TELECOM"
    assert body["id"] in {x["id"] for x in c.get("/api/clients").json()["data"]}
    assert AuditLog.objects.filter(action="CLIENT_CREATED", entity_id=body["id"]).exists()


def test_nom_en_double_refuse_insensible_a_la_casse():
    create_client("Okoumé Télécom")
    r = client_for(create_user(Role.COMMERCIAL)).post("/api/clients", {"name": "okoumé télécom"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "CLIENT_ALREADY_EXISTS"


def test_secteur_vide_devient_null():
    r = client_for(create_user(Role.ADMIN)).post(
        "/api/clients", {"name": "Sans secteur", "sector": ""}
    )
    assert r.status_code == 201 and r.json()["data"]["sector"] is None


def test_admin_modifie_nom_et_secteur():
    admin = create_user(Role.ADMIN)
    cl = create_client("Ancien nom", sector="BANQUE")
    other = create_client("Pris")
    c = client_for(admin)
    r = c.patch(f"/api/admin/clients/{cl.id}", {"name": "Nouveau nom", "sector": None})
    assert r.status_code == 200
    assert r.json()["data"]["name"] == "Nouveau nom" and r.json()["data"]["sector"] is None
    assert r.json()["data"]["projectCount"] == 0
    r = c.patch(f"/api/admin/clients/{cl.id}", {"name": other.name.upper()})
    assert r.status_code == 409
    assert AuditLog.objects.filter(action="CLIENT_UPDATED", entity_id=cl.id).count() == 1
