"""POST /api/auth/password (son propre mot de passe) et PATCH /api/admin/users/:id."""

import pytest

from accounts.models import Role
from core.models import AuditLog
from core.tests.factories import PASSWORD, client_for, create_user

pytestmark = pytest.mark.django_db

NEW_PASSWORD = "Nouveau-Passw0rd!2026"


def test_changement_garde_la_session_courante(api_csrf):
    user = create_user(Role.COMMERCIAL)
    api_csrf.login_as(user)
    r = api_csrf.post(
        "/api/auth/password",
        {"currentPassword": PASSWORD, "newPassword": NEW_PASSWORD},
        **api_csrf.csrf_headers(),
    )
    assert r.status_code == 204, r.content
    assert api_csrf.get("/api/auth/me").status_code == 200  # toujours connecté
    user.refresh_from_db()
    assert user.check_password(NEW_PASSWORD)
    assert AuditLog.objects.filter(action="PASSWORD_CHANGED", entity_id=user.id).exists()


def test_autres_sessions_invalidees():
    user = create_user(Role.COMMERCIAL)
    other_session, current = client_for(user), client_for(user)
    r = current.post(
        "/api/auth/password", {"currentPassword": PASSWORD, "newPassword": NEW_PASSWORD}
    )
    assert r.status_code == 204
    assert other_session.get("/api/auth/me").status_code == 401


@pytest.mark.parametrize(
    ("payload", "field"),
    [
        ({"currentPassword": "faux", "newPassword": NEW_PASSWORD}, "currentPassword"),
        ({"currentPassword": PASSWORD, "newPassword": PASSWORD}, "newPassword"),
        ({"currentPassword": PASSWORD, "newPassword": "1234567890"}, "newPassword"),
    ],
)
def test_validation(payload, field):
    r = client_for(create_user(Role.DG)).post("/api/auth/password", payload)
    assert r.status_code == 400
    assert r.json()["error"]["message"].startswith(field)


def test_csrf_exige(api_csrf):
    api_csrf.login_as(create_user(Role.DG))
    r = api_csrf.post(
        "/api/auth/password", {"currentPassword": PASSWORD, "newPassword": NEW_PASSWORD}
    )
    assert r.status_code == 403 and r.json()["error"]["code"] == "CSRF_FAILED"


# ── PATCH /admin/users/:id ───────────────────────────────────────────────────
def test_admin_change_nom_role_et_reinitialise_le_mot_de_passe():
    admin = create_user(Role.ADMIN)
    target = create_user(Role.DG)
    target_session = client_for(target)
    r = client_for(admin).patch(
        f"/api/admin/users/{target.id}",
        {"name": "Nom corrigé", "role": "COMMERCIAL", "password": NEW_PASSWORD},
    )
    assert r.status_code == 200, r.content
    body = r.json()["data"]
    assert body["name"] == "Nom corrigé" and body["role"] == "COMMERCIAL" and "password" not in body
    target.refresh_from_db()
    assert target.check_password(NEW_PASSWORD)
    assert target_session.get("/api/auth/me").status_code == 401  # sessions révoquées
    log = AuditLog.objects.get(action="USER_UPDATED", entity_id=target.id)
    assert log.after["password_reset"] is True and NEW_PASSWORD not in str(log.after)


def test_dernier_admin_ne_peut_pas_etre_retrograde():
    admin = create_user(Role.ADMIN)
    r = client_for(admin).patch(f"/api/admin/users/{admin.id}", {"role": "DG"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "LAST_ADMIN"


def test_requete_vide_refusee():
    admin = create_user(Role.ADMIN)
    r = client_for(admin).patch(f"/api/admin/users/{create_user().id}", {})
    assert r.status_code == 400


def test_patch_sans_changement_n_ecrit_pas_d_audit():
    from accounts.models import User

    admin = create_user(Role.ADMIN)
    target = User.objects.create_user(
        email="jean.mbala@gtv.ga", password=PASSWORD, name="Jean Mbala", role=Role.DG
    )
    r = client_for(admin).patch(
        f"/api/admin/users/{target.id}", {"name": target.name, "role": target.role}
    )
    assert r.status_code == 200
    assert not AuditLog.objects.filter(action="USER_UPDATED", entity_id=target.id).exists()
