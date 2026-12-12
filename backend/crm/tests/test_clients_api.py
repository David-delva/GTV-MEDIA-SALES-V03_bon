import pytest

from accounts.models import Role
from core.models import AuditLog
from core.tests.factories import (
    client_for,
    create_client,
    create_project,
    create_user,
    setup_catalog,
)

pytestmark = pytest.mark.django_db


def test_clients_actifs_tries_par_nom_et_dto():
    create_client("Zeta", sector="BANQUE")
    create_client("Alpha")
    create_client("Inactif", is_active=False)
    r = client_for(create_user(Role.COMMERCIAL)).get("/api/clients")
    data = r.json()["data"]
    assert [c["name"] for c in data] == ["Alpha", "Zeta"]
    assert (
        set(data[0]) == {"id", "name", "sector", "accountManager"} and data[1]["sector"] == "BANQUE"
    )
    assert client_for().get("/api/clients").status_code == 401


def test_admin_liste_tous_avec_nombre_de_projets():
    admin = create_user(Role.ADMIN)
    card = setup_catalog(admin)["card"]
    c1, c2 = create_client("Avec projets"), create_client("Inactif", is_active=False)
    create_project(admin, card, c1)
    create_project(admin, card, c1)
    data = {c["name"]: c for c in client_for(admin).get("/api/admin/clients").json()["data"]}
    assert data["Avec projets"]["projectCount"] == 2 and data["Inactif"]["isActive"] is False
    assert data["Inactif"]["projectCount"] == 0 and c2.name in data


def test_creation_et_bascule_active():
    admin = create_user(Role.ADMIN)
    c = client_for(admin)
    r = c.post("/api/admin/clients", {"name": "Nouveau client", "sector": "TELECOM"})
    assert r.status_code == 201 and r.json()["data"]["isActive"] is True
    cid = r.json()["data"]["id"]
    r = c.patch(f"/api/admin/clients/{cid}/active", {"isActive": False})
    assert r.json()["data"] == {"id": cid, "isActive": False}
    assert cid not in {x["id"] for x in c.get("/api/clients").json()["data"]}
    assert AuditLog.objects.filter(action="CLIENT_DEACTIVATED", entity_id=cid).exists()
    assert c.patch(f"/api/admin/clients/{cid}/active", {"isActive": "oui?"}).status_code == 400
    assert c.post("/api/admin/clients", {"name": ""}).status_code == 400


def test_gestion_reservee_aux_admins():
    c = client_for(create_user(Role.COMMERCIAL))
    assert c.get("/api/admin/clients").status_code == 403
    assert c.post("/api/admin/clients", {"name": "X"}).status_code == 403


def test_clients_details_filtre_les_inactifs():
    create_client("Actif")
    create_client("Désactivé", is_active=False)
    r = client_for(create_user(Role.COMMERCIAL)).get("/api/clients?details=1")
    assert r.status_code == 200
    assert [c["name"] for c in r.json()["data"]] == ["Actif"]
