# backend/projects/tests/test_simulation_calculator.py
"""Port de ``simulationCalculator.test.ts`` (tâche N4) + cas propres au port Python.

Vérifie : précision décimale (ENF-13), coefficients, remises, totaux, drapeaux de données
manquantes. Moteur pur : aucun accès base.
"""

from dataclasses import replace
from decimal import Decimal

import pytest

from projects.engine.simulation_calculator import (
    DISCLAIMER,
    DiscountRule,
    LineReferenceData,
    SimulationLineInput,
    compute_cout_brut,
    compute_media_kpis,
    compute_simulation,
    compute_taux_remise,
    compute_totals,
)

D = Decimal


# ── compute_cout_brut — précision décimale (ENF-13) ──────────────────────────
class TestComputeCoutBrut:
    def test_sans_coefficients_tarif_x_quantite(self):
        cout, flags = compute_cout_brut(100_000, 5, None, None)
        assert cout == 50_000_000  # 100 000 × 5 = 500 000 XAF = 50 000 000 centimes
        assert "COEF_TRANCHE_ABSENT" in flags
        assert "COEF_SAISONNALITE_ABSENT" in flags
        assert flags == ["COEF_TRANCHE_ABSENT", "COEF_SAISONNALITE_ABSENT"]

    def test_avec_coef_tranche_prime_time(self):
        cout, flags = compute_cout_brut(100_000, 3, D("1.5"), D("1.0"))
        assert cout == 45_000_000  # 100 000 × 3 × 1,5 × 1,0 = 450 000 XAF
        assert flags == []

    def test_pas_d_erreur_de_flottant_sur_des_valeurs_decimales(self):
        cout, _ = compute_cout_brut(333.33, 3, D("1.0"), D("1.0"))
        assert cout == 99_999  # 333,33 × 3 = 999,99 XAF — exact en centimes

    def test_le_classique_0_1_plus_0_2(self):
        # En float : 0.1 × 3 = 0.30000000000000004. En centimes Decimal : exactement 30.
        cout, _ = compute_cout_brut(D("0.1"), 3, D(1), D(1))
        assert cout == 30

    def test_un_float_est_converti_sans_bruit_binaire(self):
        assert compute_cout_brut(0.1, 3, 1.0, 1.0)[0] == 30

    def test_arrondi_math_round_la_moitie_monte(self):
        # 0,005 XAF × 100 = 0,5 centime → 1 (Python round() donnerait 0)
        assert compute_cout_brut(D("0.005"), 1, D(1), D(1))[0] == 1
        # 2,5 centimes → 3 (Python round() donnerait 2)
        assert compute_cout_brut(D("0.025"), 1, D(1), D(1))[0] == 3

    def test_un_coefficient_zero_n_est_pas_traite_comme_absent(self):
        cout, flags = compute_cout_brut(100_000, 5, D(0), D(1))
        assert (cout, flags) == (0, [])  # ``??`` de TS : seul None est « absent »

    def test_un_seul_coefficient_absent(self):
        _, flags = compute_cout_brut(100, 1, D("1.2"), None)
        assert flags == ["COEF_SAISONNALITE_ABSENT"]

    def test_retourne_un_entier_de_centimes(self):
        cout, _ = compute_cout_brut(D("1234.5"), 7, D("1.15"), D("0.9"))
        assert isinstance(cout, int)


# ── compute_taux_remise ──────────────────────────────────────────────────────
class TestComputeTauxRemise:
    rules = [
        DiscountRule("volume", 5, D(5)),
        DiscountRule("volume", 10, D(10)),
        DiscountRule("volume", 20, D(15)),
    ]

    def test_aucune_remise_sous_le_seuil_minimum(self):
        assert compute_taux_remise(3, self.rules) == 0

    def test_palier_5_pour_cent_pour_qty_7(self):
        assert compute_taux_remise(7, self.rules) == D("0.05")

    def test_palier_15_pour_cent_pour_qty_25(self):
        assert compute_taux_remise(25, self.rules) == D("0.15")

    def test_aucune_remise_si_regles_vides_rg_05(self):
        assert compute_taux_remise(100, []) == 0

    @pytest.mark.parametrize(
        ("quantity", "expected"),
        [(4, "0"), (5, "0.05"), (9, "0.05"), (10, "0.10"), (19, "0.10"), (20, "0.15")],
    )
    def test_les_seuils_sont_inclusifs(self, quantity, expected):
        assert compute_taux_remise(quantity, self.rules) == D(expected)

    def test_l_ordre_des_regles_est_sans_effet(self):
        assert compute_taux_remise(12, list(reversed(self.rules))) == D("0.10")

    def test_le_taux_retourne_est_un_decimal(self):
        assert isinstance(compute_taux_remise(7, self.rules), Decimal)

    def test_remise_conditionnelle_toujours_prise_en_compte(self):
        """Comportement du moteur TS reproduit : l'appelant ne passe que les règles satisfaites."""
        rules = [*self.rules, DiscountRule("conditional", 0, D(12))]
        assert compute_taux_remise(1, rules) == D("0.12")  # même sans palier de volume atteint

    def test_le_meilleur_taux_l_emporte_sans_cumul(self):
        rules = [DiscountRule("volume", 5, D(10)), DiscountRule("conditional", 0, D(7))]
        assert compute_taux_remise(10, rules) == D("0.10")
        rules = [DiscountRule("volume", 5, D(10)), DiscountRule("conditional", 0, D(20))]
        assert compute_taux_remise(10, rules) == D("0.20")

    def test_taux_decimal_en_entree_float_accepte(self):
        assert compute_taux_remise(5, [DiscountRule("volume", 5, 2.5)]) == D("0.025")


# ── compute_simulation — intégration complète ────────────────────────────────
LINE_INPUT = SimulationLineInput(
    format_id="fmt-spot-30",
    support_id="sup-gtv1",
    daypart="PRIME",
    duration_sec=30,
    quantity=10,
    period_start="2025-06-01",
    period_end="2025-07-15",
    is_locked=False,
)

REF_DATA = LineReferenceData(
    tarif_base=D(100_000),  # DEMO_FICTIF XAF
    min_order=5,
    coef_tranche=D("1.5"),  # prime time
    coef_saisonnalite=D("1.0"),
    discount_rules=[DiscountRule("volume", 10, D(10))],
    audience_absolue=D(50_000),  # DEMO_FICTIF contacts/passage
    part_audience_pct=D("5.0"),  # DEMO_FICTIF %
)

REF_MAP = {"fmt-spot-30": REF_DATA}


class TestComputeSimulation:
    def test_calcul_complet_brut_remise_net_grp_cpm(self):
        out = compute_simulation([LINE_INPUT], REF_MAP, 1_500_000, D("0.18"))

        assert out.lines[0].cout_brut_ht == 1_500_000  # 100 000 × 10 × 1,5 × 1,0
        assert out.lines[0].cout_net_ht == 1_350_000  # remise 10 %
        assert out.lines[0].taux_remise == D("0.10")
        assert out.grp_total == 50  # 5,0 % × 10 passages
        assert out.total_contacts == 500_000  # 50 000 × 10
        assert out.cpm_total == 2_700  # 1 350 000 / (500 000 / 1000)

    def test_totaux_ht_tva_ttc_et_ecart_au_budget(self):
        out = compute_simulation([LINE_INPUT], REF_MAP, 1_500_000, D("0.18"))
        assert out.total_ht == 1_350_000
        assert out.total_ttc == 1_593_000  # 1 350 000 × 1,18
        assert out.budget_gap == -150_000  # négatif = sous le budget
        assert out.budget_status == "within"
        assert out.tva_rate == D("0.18")

    def test_drapeau_audience_non_communiquee_si_audience_absolue_absente(self):
        ref = replace(REF_DATA, audience_absolue=None, part_audience_pct=None)
        out = compute_simulation([LINE_INPUT], {"fmt-spot-30": ref}, 1_500_000, D("0.18"))
        assert "AUDIENCE_NON_COMMUNIQUEE" in out.data_flags
        assert "AUDIENCE_NON_COMMUNIQUEE" in out.lines[0].data_flags
        assert out.grp_total is None
        assert out.cpm_total is None
        assert out.total_contacts is None

    def test_budget_status_over_hard_au_dessus_de_110_pour_cent(self):
        out = compute_simulation([LINE_INPUT], REF_MAP, 1_000_000, D("0.18"))
        assert out.budget_status == "over_hard"  # 1 350 000 > 1 000 000 × 1,10

    def test_disclaimer_toujours_present(self):
        out = compute_simulation([LINE_INPUT], REF_MAP, 2_000_000, D("0.18"))
        assert "indicative" in out.disclaimer
        assert "non contractuelle" in out.disclaimer
        assert out.disclaimer == DISCLAIMER

    # ── cas propres au port Python ───────────────────────────────────────────
    @pytest.mark.parametrize(
        ("budget", "status"),
        [
            (1_350_000, "within"),  # ratio = 1,00 pile
            (1_340_000, "over_soft"),  # 1,0075
            (1_227_273, "over_soft"),  # 1,10 − ε
            (1_227_272, "over_hard"),  # 1,100001
            (0, "within"),  # budget nul → ratio traité comme 0
        ],
    )
    def test_statuts_budgetaires_aux_bornes(self, budget, status):
        out = compute_simulation([LINE_INPUT], REF_MAP, budget, D("0.18"))
        assert out.budget_status == status

    def test_les_montants_sont_des_decimal_jamais_des_float(self):
        out = compute_simulation([LINE_INPUT], REF_MAP, 1_500_000, 0.18)  # TVA fournie en float
        line = out.lines[0]
        for value in (
            line.taux_remise, line.cout_brut_ht, line.cout_net_ht, line.weight_pct,
            out.total_ht, out.total_ttc, out.budget_gap, out.tva_rate, out.cpm_total,
            out.grp_total, out.total_contacts,
        ):  # fmt: skip
            assert isinstance(value, Decimal)
        assert out.tva_rate == D("0.18")  # 0.18 float → Decimal('0.18'), pas 0.17999999…

    def test_exactitude_sur_des_montants_a_virgule(self):
        """Trois lignes à 333,33 XAF : 999,99 exactement, sans dérive de flottant."""
        ref = LineReferenceData(D("333.33"), 1, D(1), D(1))
        lines = [replace(LINE_INPUT, format_id=f"f{i}", quantity=1) for i in range(3)]
        out = compute_simulation(lines, {f"f{i}": ref for i in range(3)}, 1000, D("0.18"))
        assert out.total_ht == D("999.99")
        assert out.total_ttc == D("1179.99")  # TVA = round(99999 × 0,18) / 100 = 180,00 − 0,01…

    def test_poids_par_ligne_arrondis_a_2_decimales_et_somment_a_100(self):
        ref_a = LineReferenceData(D(100_000), 1, D(1), D(1))
        ref_b = LineReferenceData(D(200_000), 1, D(1), D(1))
        lines = [
            replace(LINE_INPUT, format_id="a", quantity=1),
            replace(LINE_INPUT, format_id="b", quantity=1),
        ]
        out = compute_simulation(lines, {"a": ref_a, "b": ref_b}, 1_000_000, D("0.18"))
        assert [line.weight_pct for line in out.lines] == [D("33.33"), D("66.67")]
        assert sum(line.weight_pct for line in out.lines) == 100

    def test_ligne_sans_donnees_de_reference_est_a_zero(self):
        orphan = replace(LINE_INPUT, format_id="inconnu")
        out = compute_simulation([LINE_INPUT, orphan], REF_MAP, 1_500_000, D("0.18"))
        empty = out.lines[1]
        assert (empty.cout_brut_centimes, empty.cout_net_centimes, empty.weight_pct) == (0, 0, 0)
        assert empty.contacts is None and empty.grp is None
        assert empty.data_flags == ["AUDIENCE_NON_COMMUNIQUEE"]
        # Particularité du moteur TS : le drapeau n'est pas remonté globalement
        assert "AUDIENCE_NON_COMMUNIQUEE" not in out.data_flags
        # … mais les KPIs globaux sont neutralisés (contacts inconnus pour la ligne orpheline)
        assert out.cpm_total is None and out.total_contacts is None

    def test_drapeaux_de_coefficients_absents_remontes_une_seule_fois(self):
        ref = replace(REF_DATA, coef_tranche=None, coef_saisonnalite=None)
        out = compute_simulation(
            [LINE_INPUT, replace(LINE_INPUT, quantity=4)],
            {"fmt-spot-30": ref},
            1_000_000,
            D("0.18"),
        )
        assert out.data_flags == ["COEF_TRANCHE_ABSENT", "COEF_SAISONNALITE_ABSENT"]
        assert out.lines[0].data_flags == ["COEF_TRANCHE_ABSENT", "COEF_SAISONNALITE_ABSENT"]

    def test_grp_absent_mais_contacts_presents(self):
        ref = replace(REF_DATA, part_audience_pct=None)
        out = compute_simulation([LINE_INPUT], {"fmt-spot-30": ref}, 1_500_000, D("0.18"))
        assert out.grp_total is None
        assert out.total_contacts == 500_000 and out.cpm_total == 2_700

    def test_remise_appliquee_selon_la_quantite_de_la_ligne(self):
        out = compute_simulation([replace(LINE_INPUT, quantity=9)], REF_MAP, 1_500_000, D("0.18"))
        assert out.lines[0].taux_remise == 0  # seuil de 10 non atteint
        assert out.lines[0].cout_net_ht == out.lines[0].cout_brut_ht == 1_350_000  # 100 k × 9 × 1,5

    def test_determinisme(self):
        a = compute_simulation([LINE_INPUT], REF_MAP, 1_500_000, D("0.18"))
        b = compute_simulation([LINE_INPUT], REF_MAP, 1_500_000, D("0.18"))
        assert a.to_dict() == b.to_dict()

    def test_plan_vide(self):
        out = compute_simulation([], REF_MAP, 1_000_000, D("0.18"))
        assert out.lines == []
        assert (out.total_ht, out.total_ttc, out.budget_gap) == (0, 0, -1_000_000)
        assert out.budget_status == "within"
        # TS : every() sur un tableau vide est vrai → contacts/GRP nuls, CPM non calculable
        assert out.total_contacts == 0 and out.grp_total == 0 and out.cpm_total is None


class TestComputeTotalsAndKpis:
    def test_tva_arrondie_au_centime(self):
        from projects.engine.simulation_calculator import SimulationLineOutput

        line = SimulationLineOutput("f", 0, D(0), 10_001, D(0), D("100.01"), D(0), None, None)
        totals = compute_totals([line], D("0.18"), 1000)
        assert totals.total_ht == D("100.01")
        assert totals.total_ttc == D("118.01")  # 10 001 × 0,18 = 1800,18 → 1800 c = 18,00

    def test_kpis_neutralises_si_une_ligne_n_a_pas_de_contacts(self):
        from projects.engine.simulation_calculator import SimulationLineOutput

        with_contacts = SimulationLineOutput("a", 0, D(0), 0, D(0), D(1000), D(0), D(500), D(1))
        without = SimulationLineOutput("b", 0, D(0), 0, D(0), D(0), D(0), None, None)
        kpis = compute_media_kpis([with_contacts, without])
        assert (kpis.grp_total, kpis.cpm_total, kpis.total_contacts) == (None, None, None)
