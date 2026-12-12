"""GET /api/rate-cards/:id : la grille d'un projet reste lisible après son archivage."""

import pytest

from accounts.models import Role
from core.tests.factories import client_for, create_rate_card, create_user, setup_catalog

pytestmark = pytest.mark.django_db


def test_grille_archivee_lisible_par_un_commercial():
    admin = create_user(Role.ADMIN)
    cat = setup_catalog(admin)
    card = cat["card"]
    card.is_default = False
    card.status = "ARCHIVED"
    card.save()
    r = client_for(create_user(Role.COMMERCIAL)).get(f"/api/rate-cards/{card.id}")
    assert r.status_code == 200
    body = r.json()["data"]
    assert body["status"] == "ARCHIVED" and len(body["lines"]) == 2
    assert {"formatId", "grossPrice", "discountMaxPct"} <= set(body["lines"][0])


def test_brouillon_reserve_a_l_admin():
    admin = create_user(Role.ADMIN)
    draft = create_rate_card(admin, status="DRAFT")
    assert (
        client_for(create_user(Role.COMMERCIAL)).get(f"/api/rate-cards/{draft.id}").status_code
        == 404
    )
    assert client_for(admin).get(f"/api/rate-cards/{draft.id}").status_code == 200
