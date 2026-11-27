# backend/scoring/tests/test_scoring_engine.py
"""Port de ``scoringEngine.test.ts`` (tâche N2) + cas propres au port Python."""

import math

from scoring.engine.scoring_engine import (
    DEFAULT_WEIGHTS,
    Audience,
    RateLine,
    _round,
    score_campaign_option,
)

RATE_LINE = RateLine(gross_price=500_000, is_negotiable=True)  # DEMO_FICTIF — XAF
AUDIENCE = Audience(affinity_index=125, reach_pct=35.0, grp=12.5, period_end="2025-03-31")


def test_indisponible_si_pas_de_ligne_tarifaire():
    result = score_campaign_option(None, AUDIENCE)
    assert result["mode"] == "INDISPONIBLE"
    assert result["score"] is None
    assert result["missing_criteria"] == ["affinite", "reach", "efficacite", "dispo"]


def test_degrade_total_si_audience_absente():
    result = score_campaign_option(RATE_LINE, None)
    assert result["mode"] == "DÉGRADÉ_TOTAL"
    assert result["score"] is not None  # « dispo » reste calculable
    assert "affinite" in result["missing_criteria"] and "reach" in result["missing_criteria"]


def test_degrade_partiel_si_seul_laffinite_manque():
    partial = Audience(affinity_index=None, reach_pct=35.0, grp=12.5, period_end="2025-03-31")
    result = score_campaign_option(RATE_LINE, partial)
    assert result["mode"] == "DÉGRADÉ_PARTIEL"
    # l'efficacité manque aussi : le CPM de référence est NaN tant que GTV ne l'a pas fourni
    assert result["missing_criteria"] == ["affinite", "efficacite"]
    assert result["score"] is not None


def test_les_poids_redistribues_somment_a_un():
    for audience in (None, AUDIENCE):
        result = score_campaign_option(RATE_LINE, audience)
        total = sum(c["weight"] for c in result["detail"].values())
        assert math.isclose(total, 1, abs_tol=1e-5)


def test_score_entre_0_et_100():
    result = score_campaign_option(RATE_LINE, AUDIENCE)
    assert 0 <= result["score"] <= 100


def test_data_freshness_reflete_la_periode_de_laudience():
    assert score_campaign_option(RATE_LINE, AUDIENCE)["data_freshness"] == "2025-03-31"


def test_non_negociable_donne_dispo_0_5_pas_0():
    rigid = RateLine(gross_price=500_000, is_negotiable=False)
    assert score_campaign_option(rigid, None)["detail"]["dispo"]["score"] == 0.5


def test_explications_sur_les_criteres_actifs():
    reasons = score_campaign_option(RATE_LINE, AUDIENCE)["reasons"]
    assert 0 < len(reasons) <= 3


# ── cas propres au port Python ───────────────────────────────────────────────
def test_valeurs_calculees_a_la_main():
    """Affinité 125 -> 0,75 ; couverture 35 % -> 0,35 ; dispo -> 1 ; efficacité absente (CPM NaN).
    Poids actifs 0,4 / 0,3 / 0,1 (somme 0,8) -> 0,5 / 0,375 / 0,125.
    Score = 0,5×0,75 + 0,375×0,35 + 0,125×1 = 0,63125 -> 63,1 (arrondi à 1 décimale)."""
    result = score_campaign_option(RATE_LINE, AUDIENCE)
    assert result["detail"]["affinite"]["weight"] == 0.5
    assert result["detail"]["reach"]["weight"] == 0.375
    assert result["detail"]["dispo"]["weight"] == 0.125
    assert result["detail"]["efficacite"] == {"score": None, "weight": 0, "raw_value": 12.5}
    assert result["score"] == 63.1
    assert result["reasons"][0] == "Affinité cible prise en compte"


def test_efficacite_calculee_quand_le_cpm_de_reference_est_fourni():
    # CPM implicite = 500 000 / 12,5 = 40 000 ; avec une référence de 100 000 -> 1 - 0,4 = 0,6
    result = score_campaign_option(RATE_LINE, AUDIENCE, cpm_ref=100_000)
    assert result["mode"] == "COMPLET"
    assert math.isclose(result["detail"]["efficacite"]["score"], 0.6)
    assert math.isclose(sum(c["weight"] for c in result["detail"].values()), 1, abs_tol=1e-5)


def test_poids_personnalises_pris_en_compte():
    only_dispo = {"affinite": 0, "reach": 0, "efficacite": 0, "dispo": 1}
    result = score_campaign_option(RATE_LINE, AUDIENCE, only_dispo)
    assert result["score"] == 100.0


def test_arrondi_a_la_javascript_la_moitie_monte():
    assert _round(2.5, 0) == 3  # round(2.5) Python donnerait 2 (arrondi bancaire)
    assert _round(0.25, 1) == 0.3
    assert _round(63.125, 1) == 63.1


def test_poids_par_defaut_somment_a_un():
    assert math.isclose(sum(DEFAULT_WEIGHTS.values()), 1)
