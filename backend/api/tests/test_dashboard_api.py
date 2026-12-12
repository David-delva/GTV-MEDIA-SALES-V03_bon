import pytest

from accounts.models import Role
from core.tests.factories import client_for, create_project, create_user, setup_catalog

pytestmark = pytest.mark.django_db


def test_tableau_de_bord_admin():
    admin = create_user(Role.ADMIN)
    ctx = setup_catalog(admin)
    create_user(Role.COMMERCIAL)
    inactive = create_user(Role.DG)
    inactive.is_active = False
    inactive.save()
    create_project(admin, ctx["card"], status="DRAFT")
    create_project(admin, ctx["card"], status="SUBMITTED")
    create_project(admin, ctx["card"], status="CLOSED_WON")

    r = client_for(admin).get("/api/admin/dashboard")
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["rateCards"]["total"] == 1 and d["rateCards"]["byStatus"]["ACTIVE"] == 1
    assert d["rateCards"]["defaultName"] == "Grille 2026"
    assert d["users"]["total"] == 3 and d["users"]["active"] == 2
    assert d["users"]["byRole"] == {"ADMIN": 1, "COMMERCIAL": 1, "DG": 1}
    assert d["projects"]["total"] == 3 and d["projects"]["open"] == 2
    assert d["projects"]["byStatus"]["CLOSED_LOST"] == 0
    assert d["visitorRequests"] == {
        "total": 0,
        "open": 0,
        "byStatus": {**{k: 0 for k in d["visitorRequests"]["byStatus"]}},
    }


def test_tableau_de_bord_reserve_aux_admins():
    assert client_for(create_user(Role.COMMERCIAL)).get("/api/admin/dashboard").status_code == 403
    assert client_for().get("/api/admin/dashboard").status_code == 401
