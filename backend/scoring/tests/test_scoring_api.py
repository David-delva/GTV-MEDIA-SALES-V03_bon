import pytest

from accounts.models import Role
from core.tests.factories import (
    client_for,
    create_audience,
    create_rate_card,
    create_user,
    setup_catalog,
)
from scoring.models import ScoringWeightSet
from scoring.services import active_weights

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin():
    return create_user(Role.ADMIN)


def body(ctx, **over):
    return {
        "options": [
            {"formatId": str(ctx["fmt_a"].id), "daypart": "PRIME", "channel": "GTV1"},
            {"formatId": str(ctx["fmt_b"].id), "daypart": "DAY", "channel": "GTV1"},
            {
                "formatId": str(ctx["fmt_a"].id),
                "daypart": "NUIT",
                "channel": "GTV1",
            },  # pas de tarif
        ],
        "targetSegment": "FEMMES_25_49",
        **over,
    }


def test_batch_scores_et_modes(admin):
    ctx = setup_catalog(admin)
    r = client_for(create_user(Role.DG)).post("/api/scoring/batch", body(ctx))
    assert (
        r.status_code == 206
    )  # mode dégradé : l'efficacité manque tant que le CPM de référence est NaN
    a, b, c = r.json()["data"]
    assert a["option"] == {"formatId": str(ctx["fmt_a"].id), "daypart": "PRIME", "channel": "GTV1"}
    assert a["scoring"]["mode"] == "DÉGRADÉ_PARTIEL"
    assert a["scoring"]["score"] == 63.1
    assert a["scoring"]["missingCriteria"] == ["efficacite"]
    assert a["scoring"]["dataFreshness"] == "2026-03-31"
    assert a["scoring"]["detail"]["affinite"] == {"score": 0.75, "weight": 0.5, "rawValue": 125.0}
    assert b["scoring"]["mode"] == "DÉGRADÉ_TOTAL"  # ligne tarifaire OK, aucune audience
    assert b["scoring"]["detail"]["dispo"]["score"] == 0.5  # non négociable
    assert c["scoring"]["mode"] == "INDISPONIBLE" and c["scoring"]["score"] is None


def test_batch_sans_segment_ni_grille_explicite_utilise_la_grille_par_defaut(admin):
    ctx = setup_catalog(admin)
    r = client_for(admin).post("/api/scoring/batch", {"options": body(ctx)["options"][:1]})
    assert r.status_code == 206
    assert (
        r.json()["data"][0]["scoring"]["mode"] == "DÉGRADÉ_TOTAL"
    )  # pas de segment = pas d'audience


def test_batch_audience_la_plus_recente(admin):
    ctx = setup_catalog(admin)
    create_audience(
        ctx["fmt_a"], period_end=__import__("datetime").date(2026, 9, 30), affinity_index="150"
    )
    r = client_for(admin).post("/api/scoring/batch", body(ctx))
    first = r.json()["data"][0]["scoring"]
    assert first["dataFreshness"] == "2026-09-30"
    assert first["detail"]["affinite"]["score"] == 1.0


def test_batch_grille_explicite_et_inconnue(admin):
    ctx = setup_catalog(admin)
    other = create_rate_card(admin, status="DRAFT")
    r = client_for(admin).post("/api/scoring/batch", body(ctx, rateCardId=str(other.id)))
    assert all(i["scoring"]["mode"] == "INDISPONIBLE" for i in r.json()["data"])
    r = client_for(admin).post(
        "/api/scoring/batch", body(ctx, rateCardId="00000000-0000-0000-0000-000000000000")
    )
    assert r.status_code == 404


def test_batch_sans_grille_active(admin):
    r = client_for(admin).post("/api/scoring/batch", {"options": []})
    assert r.status_code == 404 and r.json()["error"]["code"] == "NO_ACTIVE_RATE_CARD"


def test_batch_liste_vide_donne_200(admin):
    setup_catalog(admin)
    r = client_for(admin).post("/api/scoring/batch", {"options": []})
    assert r.status_code == 200 and r.json() == {"data": []}


def test_batch_validation(admin):
    ctx = setup_catalog(admin)
    c = client_for(admin)
    assert c.post("/api/scoring/batch", {}).status_code == 400
    bad = {"options": [{"formatId": "x", "daypart": "PRIME", "channel": "GTV1"}]}
    assert c.post("/api/scoring/batch", bad).status_code == 400
    too_many = {"options": body(ctx)["options"][:1] * 501}
    assert c.post("/api/scoring/batch", too_many).status_code == 400


def test_batch_exige_une_connexion(admin):
    ctx = setup_catalog(admin)
    assert client_for().post("/api/scoring/batch", body(ctx)).status_code == 401


def test_batch_brouillon_refuse_aux_non_admins(admin):
    draft = create_rate_card(admin, status="DRAFT")
    r = client_for(create_user(Role.COMMERCIAL)).post(
        "/api/scoring/batch", {"rateCardId": str(draft.id), "options": []}
    )
    assert r.status_code == 404


def test_poids_lus_depuis_le_jeu_actif_sinon_repli(admin):
    assert active_weights() == {"affinite": 0.4, "reach": 0.3, "efficacite": 0.2, "dispo": 0.1}
    ScoringWeightSet.objects.create(
        version_label="v-test",
        is_active=True,
        created_by=admin,
        objective_matrix={},
        repetition_targets={},
        weights={"affinite": 0, "reach": 0, "efficacite": 0, "dispo": 1},
    )
    assert active_weights()["dispo"] == 1.0
    ctx = setup_catalog(admin)
    r = client_for(admin).post("/api/scoring/batch", body(ctx))
    assert r.json()["data"][0]["scoring"]["score"] == 100.0  # seul « dispo » pèse


def test_jeu_de_poids_c1_c6_inexploitable_par_le_moteur_simple_repli(admin):
    ScoringWeightSet.objects.create(
        version_label="v-c1c6",
        is_active=True,
        created_by=admin,
        objective_matrix={},
        repetition_targets={},
        weights={"C1": 0.2, "C2": 0.2, "C3": 0.2, "C4": 0.2, "C5": 0.1, "C6": 0.1},
    )
    assert active_weights() == {"affinite": 0.4, "reach": 0.3, "efficacite": 0.2, "dispo": 0.1}
