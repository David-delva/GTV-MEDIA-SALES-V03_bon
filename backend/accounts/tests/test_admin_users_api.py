import pytest

from accounts.models import Role, User
from core.models import AuditLog
from core.tests.factories import client_for, create_user

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin():
    return create_user(Role.ADMIN)


def new_user(**over):
    return {
        "email": "Nouveau@GTV.ga",
        "name": "Nouveau Compte",
        "role": "COMMERCIAL",
        "password": "Tres-Solide-2026!",
        **over,
    }


def test_liste_sans_mot_de_passe(admin):
    r = client_for(admin).get("/api/admin/users")
    assert r.status_code == 200
    u = r.json()["data"][0]
    assert set(u) == {"id", "email", "name", "role", "isActive", "createdAt", "clientCount"}
    assert "password" not in r.content.decode().lower()


def test_creation_normalise_hache_audite(admin):
    r = client_for(admin).post("/api/admin/users", new_user())
    assert r.status_code == 201
    d = r.json()["data"]
    assert d["email"] == "nouveau@gtv.ga" and d["role"] == "COMMERCIAL" and d["isActive"] is True
    assert "password" not in d
    user = User.objects.get(pk=d["id"])
    assert user.check_password("Tres-Solide-2026!") and user.password != "Tres-Solide-2026!"
    log = AuditLog.objects.get(action="USER_CREATED")
    assert "password" not in str(log.after) and log.after["email"] == "nouveau@gtv.ga"
    # le nouveau compte peut se connecter
    c = client_for()
    c.get("/api/auth/csrf")
    assert (
        c.post(
            "/api/auth/login", {"email": "nouveau@gtv.ga", "password": "Tres-Solide-2026!"}
        ).status_code
        == 200
    )


def test_email_deja_utilise_casse_ignoree(admin):
    create_user(email="deja@gtv.ga")
    r = client_for(admin).post("/api/admin/users", new_user(email="DEJA@gtv.ga"))
    assert r.status_code == 409 and r.json()["error"]["code"] == "EMAIL_ALREADY_USED"


@pytest.mark.parametrize(
    "over",
    [
        {"password": "court"},
        {"password": "1234567890"},
        {"password": "password123"},
        {"email": "pas-un-email"},
        {"role": "ROOT"},
        {"name": ""},
    ],
)
def test_creation_validation(admin, over):
    r = client_for(admin).post("/api/admin/users", new_user(**over))
    assert r.status_code == 400 and r.json()["error"]["code"] == "VALIDATION_ERROR"
    assert User.objects.count() == 1


def test_reserve_aux_admins():
    for role in (Role.COMMERCIAL, Role.DG):
        c = client_for(create_user(role))
        assert c.get("/api/admin/users").status_code == 403
        assert c.post("/api/admin/users", new_user()).status_code == 403
    assert client_for().get("/api/admin/users").status_code == 401


def test_desactivation_invalide_la_session_de_lutilisateur(admin):
    target = create_user(Role.COMMERCIAL)
    session = client_for(target)
    assert session.get("/api/auth/me").status_code == 200
    r = client_for(admin).patch(f"/api/admin/users/{target.id}/active", {"isActive": False})
    assert r.status_code == 200 and r.json()["data"] == {"id": str(target.id), "isActive": False}
    assert session.get("/api/auth/me").status_code == 401
    assert AuditLog.objects.filter(action="USER_DEACTIVATED", entity_id=target.id).exists()
    # réactivation
    client_for(admin).patch(f"/api/admin/users/{target.id}/active", {"isActive": True})
    assert AuditLog.objects.filter(action="USER_ACTIVATED", entity_id=target.id).exists()


def test_dernier_admin_ne_peut_pas_etre_desactive(admin):
    r = client_for(admin).patch(f"/api/admin/users/{admin.id}/active", {"isActive": False})
    assert r.status_code == 409 and r.json()["error"]["code"] == "LAST_ADMIN"
    admin.refresh_from_db()
    assert admin.is_active
    # avec un second admin actif, c'est permis
    create_user(Role.ADMIN)
    assert (
        client_for(admin)
        .patch(f"/api/admin/users/{admin.id}/active", {"isActive": False})
        .status_code
        == 200
    )


@pytest.mark.parametrize("body", [{}, {"isActive": "false"}, {"isActive": None}, {"isActive": 0}])
def test_active_exige_un_booleen(admin, body):
    t = create_user()
    assert client_for(admin).patch(f"/api/admin/users/{t.id}/active", body).status_code == 400
