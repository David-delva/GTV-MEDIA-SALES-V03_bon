import pytest

from accounts.models import Role
from core.tests.factories import client_for, create_format, create_user

pytestmark = pytest.mark.django_db


def test_formats_actifs_uniquement_et_dto():
    spot = create_format("SPOT_30S", "SPOT", 30, label="Spot 30 s")
    create_format("OLD", is_active=False)
    parrain = create_format("PARRAIN", "PARRAINAGE", None, label="Parrainage")
    r = client_for(create_user(Role.DG)).get("/api/formats")
    assert r.status_code == 200
    data = r.json()["data"]
    assert {f["code"] for f in data} == {"SPOT_30S", "PARRAIN"}
    assert next(f for f in data if f["code"] == "SPOT_30S") == {
        "id": str(spot.id),
        "code": "SPOT_30S",
        "label": "Spot 30 s",
        "category": "SPOT",
        "durationSec": 30,
    }
    assert next(f for f in data if f["id"] == str(parrain.id))["durationSec"] is None


def test_formats_exige_une_connexion():
    assert client_for().get("/api/formats").status_code == 401
