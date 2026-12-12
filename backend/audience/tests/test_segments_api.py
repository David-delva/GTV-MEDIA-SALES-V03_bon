import pytest

from accounts.models import Role
from core.tests.factories import (
    client_for,
    create_audience,
    create_format,
    create_line,
    create_rate_card,
    create_user,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def viewer():
    return create_user(Role.DG)


def test_segments_par_option_distincts_et_tries(viewer):
    fmt = create_format()
    create_audience(fmt, segment="HOMMES_18_34")
    create_audience(fmt, segment="FEMMES_25_49")
    create_audience(
        fmt, segment="FEMMES_25_49", period_end=__import__("datetime").date(2026, 6, 30)
    )
    create_audience(fmt, daypart="DAY", segment="SENIORS")  # autre tranche : exclu
    r = client_for(viewer).get(
        f"/api/audience/segments?formatId={fmt.id}&daypart=PRIME&channel=GTV1"
    )
    assert r.status_code == 200
    assert r.json()["data"] == ["FEMMES_25_49", "HOMMES_18_34"]


@pytest.mark.parametrize(
    "qs", ["", "?formatId=pas-un-uuid&daypart=PRIME&channel=GTV1", "?daypart=PRIME&channel=GTV1"]
)
def test_segments_parametres_invalides(viewer, qs):
    r = client_for(viewer).get(f"/api/audience/segments{qs}")
    assert r.status_code == 400 and r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_segments_tous_formats_limites_a_la_grille(viewer):
    admin = create_user(Role.ADMIN)
    in_card, not_in_card = create_format(), create_format()
    card = create_rate_card(admin)
    create_line(card, in_card, "PRIME", "GTV1")
    create_audience(in_card, "PRIME", "GTV1", "FEMMES_25_49")
    create_audience(in_card, "PRIME", "GTV1", "HOMMES_18_34")
    create_audience(in_card, "NUIT", "GTV1", "NOCTAMBULES")  # combinaison absente de la grille
    create_audience(not_in_card, "PRIME", "GTV1", "AUTRE_FORMAT")  # format absent de la grille
    r = client_for(viewer).get(f"/api/audience/segments/all?rateCardId={card.id}")
    assert r.status_code == 200
    assert r.json()["data"] == ["FEMMES_25_49", "HOMMES_18_34"]


def test_segments_all_grille_inconnue(viewer):
    r = client_for(viewer).get(
        "/api/audience/segments/all?rateCardId=00000000-0000-0000-0000-000000000000"
    )
    assert r.status_code == 404


def test_segments_exigent_une_connexion():
    assert client_for().get("/api/audience/segments/all?rateCardId=x").status_code == 401


def test_segments_all_brouillon_refuse_aux_non_admins(viewer):
    admin = create_user(Role.ADMIN)
    draft = create_rate_card(admin, status="DRAFT")
    assert (
        client_for(viewer).get(f"/api/audience/segments/all?rateCardId={draft.id}").status_code
        == 404
    )
    assert (
        client_for(admin).get(f"/api/audience/segments/all?rateCardId={draft.id}").status_code
        == 200
    )
