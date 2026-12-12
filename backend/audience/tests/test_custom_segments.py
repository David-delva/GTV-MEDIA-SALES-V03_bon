"""Segments cibles créés à la main, et espace de travail utilisable sans mesure d'audience."""

import pytest

from accounts.models import Role
from core.tests.factories import (
    client_for,
    create_format,
    create_line,
    create_rate_card,
    create_user,
)

pytestmark = pytest.mark.django_db


def test_nouveau_segment_visible_dans_tous_les_menus():
    admin = create_user(Role.ADMIN)
    card = create_rate_card(admin)
    create_line(card, create_format())
    api = client_for(create_user(Role.COMMERCIAL))
    url = f"/api/audience/segments/all?rateCardId={card.id}"
    assert api.get(url).json()["data"] == []

    r = api.post("/api/audience/segments", {"name": "  Commerçants   de Libreville "})
    assert r.status_code == 201 and r.json()["data"]["name"] == "Commerçants de Libreville"
    again = api.post("/api/audience/segments", {"name": "COMMERÇANTS DE LIBREVILLE"})
    assert again.status_code == 200 and again.json()["data"]["name"] == "Commerçants de Libreville"
    assert api.get(url).json()["data"] == ["Commerçants de Libreville"]
    assert client_for().get("/api/public/catalog").json()["data"]["segments"] == [
        "Commerçants de Libreville"
    ]


def test_nom_vide_refuse_et_lecture_seule_ne_cree_pas():
    assert (
        client_for(create_user(Role.ADMIN))
        .post("/api/audience/segments", {"name": "   "})
        .status_code
        == 400
    )
    r = client_for(create_user(Role.DG)).post("/api/audience/segments", {"name": "X"})
    assert r.status_code == 403


@pytest.mark.parametrize("segment", ["", "Segment sans mesure"])
def test_les_offres_restent_proposees_sans_audience(segment):
    admin = create_user(Role.ADMIN)
    card = create_rate_card(admin)
    line = create_line(card, create_format())
    r = client_for(admin).post(
        "/api/scoring/batch",
        {
            "rateCardId": str(card.id),
            "targetSegment": segment,
            "options": [{"formatId": str(line.format_id), "daypart": "PRIME", "channel": "GTV1"}],
        },
    )
    assert r.status_code in (200, 206), r.content
    assert r.json()["data"][0]["scoring"]["score"] is not None
