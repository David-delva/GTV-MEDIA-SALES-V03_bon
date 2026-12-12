# backend/scoring/tests/test_scoring_engine_full.py
"""Port de ``scoringEngineFull.test.ts`` (tâche N3) + cas propres au port Python.

Conforme EX-A01 (déterminisme vérifié) et EX-A05 (assouplissement testé).
Moteur pur : aucun accès base.
"""

import math
from dataclasses import replace
from decimal import Decimal

import pytest

from scoring.engine.scoring_engine_full import (
    CampaignBrief,
    FullWeightSet,
    ScoringCandidate,
    apply_elimination_filters,
    recommend,
    score_campaign_option_full,
)

# ── Fixtures DEMO_FICTIF ─────────────────────────────────────────────────────
DEMO_WEIGHT_SET = FullWeightSet(
    id="ws-demo",
    version_label="DEMO_V1",
    weights={"C1": 0.30, "C2": 0.25, "C3": 0.20, "C4": 0.10, "C5": 0.10, "C6": 0.05},
    objective_matrix={
        "NOTORIETE": {"SPOT": 1.0, "PARRAINAGE": 0.8, "HABILLAGE": 0.6, "BANDEAU": 0.4, "DIGITAL": 0.5, "COMMUNIQUE": 0.2},
        "TRAFIC": {"SPOT": 0.7, "PARRAINAGE": 0.5, "HABILLAGE": 0.4, "BANDEAU": 0.8, "DIGITAL": 0.9, "COMMUNIQUE": 0.3},
        "LANCEMENT": {"SPOT": 1.0, "PARRAINAGE": 0.9, "HABILLAGE": 0.7, "BANDEAU": 0.5, "DIGITAL": 0.6, "COMMUNIQUE": 0.4},
        "PROMOTION": {"SPOT": 0.8, "PARRAINAGE": 0.4, "HABILLAGE": 0.3, "BANDEAU": 0.9, "DIGITAL": 0.8, "COMMUNIQUE": 0.5},
        "IMAGE": {"SPOT": 0.7, "PARRAINAGE": 1.0, "HABILLAGE": 0.9, "BANDEAU": 0.3, "DIGITAL": 0.4, "COMMUNIQUE": 0.6},
        "SENSIBILISATION": {"SPOT": 0.9, "PARRAINAGE": 0.7, "HABILLAGE": 0.5, "BANDEAU": 0.6, "DIGITAL": 0.7, "COMMUNIQUE": 0.8},
        "RECRUTEMENT": {"SPOT": 0.5, "PARRAINAGE": 0.3, "HABILLAGE": 0.2, "BANDEAU": 0.7, "DIGITAL": 0.9, "COMMUNIQUE": 0.6},
        "EVENEMENT": {"SPOT": 0.8, "PARRAINAGE": 0.9, "HABILLAGE": 0.7, "BANDEAU": 0.6, "DIGITAL": 0.7, "COMMUNIQUE": 0.5},
    },
    repetition_targets={
        "NOTORIETE": 15, "TRAFIC": 8, "LANCEMENT": 20, "PROMOTION": 10,
        "IMAGE": 12, "SENSIBILISATION": 18, "RECRUTEMENT": 6, "EVENEMENT": 5,
    },
)  # fmt: skip

DEMO_BRIEF = CampaignBrief(
    objective="NOTORIETE",
    target_segment="FEMMES_25_49",
    budget_ht=Decimal(5_000_000),  # DEMO_FICTIF FCFA
    flexibility=Decimal("0.10"),
    period_start="2025-06-01",
    period_end="2025-07-15",
    sector_code="BRASSERIE",
    wants_exclusivity=False,
)

DEMO_CANDIDATE = ScoringCandidate(
    format_id="fmt-spot-30",
    format_category="SPOT",
    channel="CHAINE-DEMO-1",
    daypart="PRIME",
    gross_price_unit=Decimal(200_000),  # DEMO_FICTIF FCFA
    min_order=5,
    lead_time_days=7,
    is_published=True,
    affinity_index=125,  # DEMO_FICTIF
    reach_pct=35,
    grp=12,
    sector_affinities=("BRASSERIE", "TELECOM"),
    sector_exclusions=(),
)

CAMPAIGN_DURATION = 44  # jours entre le 01/06 et le 15/07


def score(
    candidate=DEMO_CANDIDATE,
    brief=DEMO_BRIEF,
    weight_set=DEMO_WEIGHT_SET,
    duration=CAMPAIGN_DURATION,
):
    return score_campaign_option_full(candidate, brief, weight_set, duration)


# ── apply_elimination_filters ────────────────────────────────────────────────
class TestEliminationFilters:
    def test_passe_un_candidat_valide(self):
        assert (
            apply_elimination_filters(DEMO_CANDIDATE, DEMO_BRIEF, CAMPAIGN_DURATION).passed is True
        )

    def test_elimine_un_format_non_publie(self):
        result = apply_elimination_filters(
            replace(DEMO_CANDIDATE, is_published=False), DEMO_BRIEF, CAMPAIGN_DURATION
        )
        assert result.passed is False
        assert "non publié" in result.reason

    def test_elimine_si_cout_dentree_depasse_budget_x_flexibilite(self):
        expensive = replace(DEMO_CANDIDATE, gross_price_unit=Decimal(1_000_000), min_order=10)
        # coût d'entrée = 10 M > 5 M × 1,10 = 5,5 M
        result = apply_elimination_filters(expensive, DEMO_BRIEF, CAMPAIGN_DURATION)
        assert result.passed is False
        assert "budget maximum" in result.reason

    def test_message_du_budget_maximum_arrondi_comme_math_round(self):
        expensive = replace(DEMO_CANDIDATE, gross_price_unit=Decimal(1_000_000), min_order=10)
        result = apply_elimination_filters(expensive, DEMO_BRIEF, CAMPAIGN_DURATION)
        assert (
            result.reason
            == "Coût d'entrée (10000000 FCFA) dépasse le budget maximum (5500000 FCFA)"
        )

    def test_cout_dentree_egal_au_budget_maximum_passe(self):
        edge = replace(DEMO_CANDIDATE, gross_price_unit=Decimal(1_100_000), min_order=5)  # = 5,5 M
        assert apply_elimination_filters(edge, DEMO_BRIEF, CAMPAIGN_DURATION).passed is True

    def test_elimine_si_secteur_incompatible(self):
        result = apply_elimination_filters(
            replace(DEMO_CANDIDATE, sector_exclusions=("BRASSERIE",)), DEMO_BRIEF, CAMPAIGN_DURATION
        )
        assert result.passed is False
        assert "BRASSERIE" in result.reason

    @pytest.mark.parametrize("lead_time", [44, 60])
    def test_elimine_si_delai_de_livraison_pas_inferieur_a_la_duree(self, lead_time):
        result = apply_elimination_filters(
            replace(DEMO_CANDIDATE, lead_time_days=lead_time), DEMO_BRIEF, CAMPAIGN_DURATION
        )
        assert result.passed is False
        assert f"({lead_time}j)" in result.reason

    def test_le_filtre_non_publie_passe_avant_les_autres(self):
        both = replace(DEMO_CANDIDATE, is_published=False, sector_exclusions=("BRASSERIE",))
        assert "non publié" in apply_elimination_filters(both, DEMO_BRIEF, CAMPAIGN_DURATION).reason


# ── score_campaign_option_full ───────────────────────────────────────────────
class TestScoreCampaignOptionFull:
    def test_score_entre_0_et_100(self):
        result = score()
        assert result.is_excluded is False
        assert 0 <= result.score <= 100

    def test_ex_a01_determinisme(self):
        assert score().score == score().score
        assert score().to_dict() == score().to_dict()

    def test_c2_neutralise_a_0_5_si_affinite_absente_avec_drapeau(self):
        result = score(replace(DEMO_CANDIDATE, affinity_index=None))
        assert result.criteria_scores["C2"].is_neutral is True
        assert result.criteria_scores["C2"].value == 0.5
        assert "AUDIENCE_NON_COMMUNIQUEE" in result.flags

    def test_c6_bonus_si_secteur_dans_les_affinites(self):
        with_affinity = score()
        without_affinity = score(replace(DEMO_CANDIDATE, sector_affinities=()))
        assert with_affinity.score > without_affinity.score

    def test_trois_raisons_retournees(self):
        reasons = score().reasons
        assert len(reasons) == 3
        assert all(isinstance(r, str) for r in reasons)

    def test_redistribue_les_poids_sans_penaliser_les_donnees_absentes(self):
        result = score(replace(DEMO_CANDIDATE, affinity_index=None))
        total = sum(c.weight for c in result.criteria_scores.values())
        assert result.criteria_scores["C2"].weight == 0
        assert math.isclose(total, 1, abs_tol=1e-5)

    # ── cas propres au port Python ───────────────────────────────────────────
    def test_valeurs_calculees_a_la_main(self):
        """C1=1,0 · C2=(125−50)/100=0,75 · C3=1 (coût 1 M ≤ budget 5 M) · C4=1 (7 < 44) ·
        C5=min(1, ⌊5 M/200 k⌋/15)=1 · C6=1. Poids 0,30/0,25/0,20/0,10/0,10/0,05 (somme 1).
        Score = 100 × (0,30 + 0,1875 + 0,20 + 0,10 + 0,10 + 0,05) = 93,75 → 93,8 (la moitié monte)."""
        result = score()
        values = {k: c.value for k, c in result.criteria_scores.items()}
        assert values == {"C1": 1.0, "C2": 0.75, "C3": 1.0, "C4": 1.0, "C5": 1.0, "C6": 1.0}
        assert result.score == 93.8
        assert result.rank == 0 and result.flags == []

    def test_sans_affinite_sectorielle_c6_est_neutre_et_ses_poids_sont_redistribues(self):
        """C6 neutre (exclu) : poids actifs 0,95 → score = 100 × 0,8875 / 0,95 = 93,4."""
        result = score(replace(DEMO_CANDIDATE, sector_affinities=()))
        assert result.criteria_scores["C6"].is_neutral and result.criteria_scores["C6"].weight == 0
        assert result.score == 93.4

    def test_c1_neutre_si_la_matrice_ne_couvre_pas_la_categorie(self):
        result = score(replace(DEMO_CANDIDATE, format_category="AUTRE"))
        assert result.criteria_scores["C1"].is_neutral is True
        assert result.criteria_scores["C1"].value == 0.5
        assert result.criteria_scores["C1"].weight == 0
        assert "DONNEE_PARTIELLE" in result.flags

    def test_c1_neutre_si_l_objectif_est_absent_de_la_matrice(self):
        result = score(brief=replace(DEMO_BRIEF, objective="INCONNU"))
        assert result.criteria_scores["C1"].is_neutral is True
        # C5 : pas de passages recommandés pour cet objectif → neutre aussi
        assert result.criteria_scores["C5"].value is None

    def test_c3_non_calculable_si_flexibilite_stricte(self):
        """Comportement du moteur TS reproduit : flexibilité 0 → budget_max = budget → C3 neutre."""
        result = score(brief=replace(DEMO_BRIEF, flexibility=Decimal(0)))
        c3 = result.criteria_scores["C3"]
        assert c3.value is None and c3.is_neutral and c3.weight == 0

    def test_c3_decroissance_lineaire_entre_budget_et_budget_max(self):
        # coût 5,25 M, budget 5 M, max 5,5 M → 1 − 0,25/0,5 = 0,5
        candidate = replace(DEMO_CANDIDATE, gross_price_unit=Decimal(1_050_000), min_order=5)
        c3 = score(candidate).criteria_scores["C3"]
        assert c3.value == 0.5
        assert c3.label == "Accessible avec une flexibilité de 10%"

    def test_c3_libelle_dans_le_budget(self):
        assert score().criteria_scores["C3"].label == "Accessible dans votre budget"

    def test_c4_disponible_sur_la_periode(self):
        c4 = score().criteria_scores["C4"]
        assert c4.value == 1.0 and c4.label == "Disponible sur votre période de campagne"

    def test_c4_non_communique_si_duree_nulle(self):
        # durée ≤ 0 : le filtre élimine d'abord (7 ≥ 0) → résultat exclu
        assert score(duration=0).is_excluded is True

    def test_c5_plafonne_a_1(self):
        cheap = replace(DEMO_CANDIDATE, gross_price_unit=Decimal(10_000), min_order=1)
        assert score(cheap).criteria_scores["C5"].value == 1.0

    def test_c5_proportionnel_aux_passages_financables(self):
        # ⌊5 M / 500 k⌋ = 10 passages sur 15 recommandés
        candidate = replace(DEMO_CANDIDATE, gross_price_unit=Decimal(500_000), min_order=1)
        c5 = score(candidate).criteria_scores["C5"]
        assert math.isclose(c5.value, 10 / 15)
        assert c5.label == "10 passages finançables sur 15 recommandés pour cet objectif"

    def test_affinite_normalisee_et_bornee(self):
        assert score(replace(DEMO_CANDIDATE, affinity_index=40)).criteria_scores["C2"].value == 0
        assert score(replace(DEMO_CANDIDATE, affinity_index=200)).criteria_scores["C2"].value == 1
        assert score(replace(DEMO_CANDIDATE, affinity_index=62.5)).criteria_scores["C2"].label == (
            "Affinité cible : indice 62.5 (base 100)"
        )

    def test_libelle_affinite_sans_decimale_parasite(self):
        assert score().criteria_scores["C2"].label == "Affinité cible : indice 125 (base 100)"

    def test_les_raisons_sont_les_trois_criteres_les_plus_contributeurs(self):
        """Contributions : C1 0,30 · C3 0,20 · C2 0,1875 · C4/C5 0,10 · C6 0,05."""
        reasons = score().reasons
        assert reasons[0] == 'Adéquation à l\'objectif "NOTORIETE" : 100%'
        assert reasons[1] == "Accessible dans votre budget"
        assert reasons[2] == "Affinité cible : indice 125 (base 100)"

    def test_poids_du_jeu_actif_jamais_codes_en_dur(self):
        only_c1 = replace(
            DEMO_WEIGHT_SET, weights={"C1": 1, "C2": 0, "C3": 0, "C4": 0, "C5": 0, "C6": 0}
        )
        result = score(weight_set=only_c1)
        assert result.criteria_scores["C1"].weight == 1
        assert result.score == 100.0

    def test_score_zero_si_aucun_poids_exploitable(self):
        none_set = replace(DEMO_WEIGHT_SET, weights={})
        result = score(weight_set=none_set)
        assert result.score == 0
        assert all(c.weight == 0 for c in result.criteria_scores.values())

    def test_format_exclu_renvoie_un_resultat_exclu_complet(self):
        result = score(replace(DEMO_CANDIDATE, is_published=False))
        assert (result.is_excluded, result.score, result.rank) == (True, 0, 0)
        assert result.exclusion_reason == "Format non publié"
        assert result.reasons == ["Format non publié"] and result.flags == []
        assert set(result.criteria_scores) == {"C1", "C2", "C3", "C4", "C5", "C6"}
        assert all(c.value is None and c.is_neutral for c in result.criteria_scores.values())

    def test_les_montants_acceptes_en_int_ou_float_sont_convertis_en_decimal(self):
        candidate = replace(DEMO_CANDIDATE)  # __post_init__ rejoué par replace
        loose = ScoringCandidate(**{**candidate.__dict__, "gross_price_unit": 200000.0})
        assert isinstance(loose.gross_price_unit, Decimal) and loose.gross_price_unit == 200000
        assert score(loose).score == score().score

    def test_to_dict_snake_case_serialisable(self):
        data = score().to_dict()
        assert data["format_id"] == "fmt-spot-30"
        assert data["criteria_scores"]["C2"] == {
            "value": 0.75, "weight": 0.25, "is_neutral": False,
            "label": "Affinité cible : indice 125 (base 100)",
        }  # fmt: skip


# ── recommend (EX-A05) ───────────────────────────────────────────────────────
class TestRecommend:
    def test_message_dassouplissement_si_aucun_candidat_ne_passe(self):
        too_expensive = replace(DEMO_CANDIDATE, gross_price_unit=Decimal(10_000_000), min_order=10)
        out = recommend([too_expensive], DEMO_BRIEF, DEMO_WEIGHT_SET, CAMPAIGN_DURATION)
        assert out.results == []
        assert out.has_assouplissement is True
        assert out.assouplissement_message

    def test_message_dassouplissement_propose_les_pistes(self):
        out = recommend([], DEMO_BRIEF, DEMO_WEIGHT_SET, CAMPAIGN_DURATION)
        assert out.has_assouplissement is True
        message = out.assouplissement_message
        assert message.startswith(
            "Aucun format ne correspond exactement à vos critères. Vous pourriez : "
        )
        assert (
            "augmenter la flexibilité budgétaire à ±20% (budget actuel : 5\u202f000\u202f000 FCFA)"
            in message
        )
        assert (
            "élargir la période de campagne" in message
            and "contacter directement la régie" in message
        )

    def test_pas_de_suggestion_de_flexibilite_si_deja_a_20_pour_cent(self):
        brief = replace(DEMO_BRIEF, flexibility=Decimal("0.20"))
        message = recommend([], brief, DEMO_WEIGHT_SET, CAMPAIGN_DURATION).assouplissement_message
        assert "flexibilité" not in message

    def test_classe_les_resultats_par_score_decroissant(self):
        low_score = replace(
            DEMO_CANDIDATE, format_id="fmt-low", format_category="COMMUNIQUE", affinity_index=60
        )
        out = recommend([DEMO_CANDIDATE, low_score], DEMO_BRIEF, DEMO_WEIGHT_SET, CAMPAIGN_DURATION)
        assert out.has_assouplissement is False
        assert out.results[0].score >= out.results[1].score
        assert [r.rank for r in out.results] == [1, 2]
        assert out.results[0].format_id == "fmt-spot-30"

    def test_les_candidats_exclus_ne_sont_pas_listes(self):
        excluded = replace(DEMO_CANDIDATE, format_id="fmt-excl", is_published=False)
        out = recommend([excluded, DEMO_CANDIDATE], DEMO_BRIEF, DEMO_WEIGHT_SET, CAMPAIGN_DURATION)
        assert [r.format_id for r in out.results] == ["fmt-spot-30"]

    def test_egalite_de_score_ordre_dentree_conserve(self):
        a = replace(DEMO_CANDIDATE, format_id="a")
        b = replace(DEMO_CANDIDATE, format_id="b")
        out = recommend([a, b], DEMO_BRIEF, DEMO_WEIGHT_SET, CAMPAIGN_DURATION)
        assert [r.format_id for r in out.results] == ["a", "b"]  # tri stable, comme Array.sort

    def test_accepte_un_generateur(self):
        out = recommend(
            (c for c in [DEMO_CANDIDATE]), DEMO_BRIEF, DEMO_WEIGHT_SET, CAMPAIGN_DURATION
        )
        assert len(out.results) == 1
