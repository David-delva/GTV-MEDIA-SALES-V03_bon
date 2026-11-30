"""Administration des formats : GET/POST /api/admin/formats, PATCH /api/admin/formats/:id."""

import pytest

from accounts.models import Role
from core.models import AuditLog
from core.tests.factories import (
    client_for,
    create_format,
    create_line,
    create_rate_card,
    create_user,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin():
    return create_user(Role.ADMIN)


def test_liste_inclut_les_inactifs_et_le_nombre_de_lignes(admin):
    active = create_format("SPOT_30S")
    create_format("OLD_FMT", is_active=False)
    create_line(create_rate_card(admin), active)
    data = {f["code"]: f for f in client_for(admin).get("/api/admin/formats").json()["data"]}
    assert data["SPOT_30S"]["lineCount"] == 1 and data["SPOT_30S"]["isActive"] is True
    assert data["OLD_FMT"]["isActive"] is False and data["OLD_FMT"]["lineCount"] == 0


def test_creation_normalise_le_code_et_journalise(admin):
    r = client_for(admin).post(
        "/api/admin/formats",
        {"code": " spot_20s ", "label": "Spot 20 s", "category": "SPOT", "durationSec": 20},
    )
    assert r.status_code == 201, r.content
    body = r.json()["data"]
    assert body["code"] == "SPOT_20S" and body["durationSec"] == 20 and body["lineCount"] == 0
    assert AuditLog.objects.filter(action="FORMAT_CREATED", entity_id=body["id"]).exists()
    # visible dans la liste publique des formats actifs
    codes = [f["code"] for f in client_for(admin).get("/api/formats").json()["data"]]
    assert "SPOT_20S" in codes


@pytest.mark.parametrize(
    "payload",
    [
        {"code": "x", "label": "Trop court", "category": "SPOT"},
        {"code": "AVEC ESPACE", "label": "Espace", "category": "SPOT"},
        {"code": "OK_CODE", "label": "Catégorie", "category": "INCONNUE"},
        {"code": "OK_CODE", "label": "Durée", "category": "SPOT", "durationSec": 0},
    ],
)
def test_validation(admin, payload):
    r = client_for(admin).post("/api/admin/formats", payload)
    assert r.status_code == 400 and r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_code_en_double_refuse(admin):
    create_format("SPOT_30S")
    r = client_for(admin).post(
        "/api/admin/formats", {"code": "spot_30s", "label": "Doublon", "category": "SPOT"}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "FORMAT_CODE_ALREADY_USED"


def test_modification_et_desactivation(admin):
    fmt = create_format("SPOT_30S", label="Ancien")
    other = create_format("SPOT_15S")
    c = client_for(admin)
    r = c.patch(f"/api/admin/formats/{fmt.id}", {"label": "Nouveau libellé", "isActive": False})
    assert r.status_code == 200 and r.json()["data"]["label"] == "Nouveau libellé"
    assert r.json()["data"]["isActive"] is False
    assert "SPOT_30S" not in [f["code"] for f in c.get("/api/formats").json()["data"]]
    r = c.patch(f"/api/admin/formats/{fmt.id}", {"code": other.code})
    assert r.status_code == 409
    assert AuditLog.objects.filter(action="FORMAT_UPDATED", entity_id=fmt.id).count() == 1


def test_format_inconnu_404(admin):
    import uuid

    r = client_for(admin).patch(f"/api/admin/formats/{uuid.uuid4()}", {"label": "x"})
    assert r.status_code == 404
