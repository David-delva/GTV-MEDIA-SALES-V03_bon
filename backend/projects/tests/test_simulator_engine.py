# backend/projects/tests/test_simulator_engine.py
"""Port de ``simulatorEngine.test.ts`` (tâche N5) + cas propres au port Python.

Couvre : calculs dérivés, rééquilibrage, verrous, cas limites. Moteur pur : aucun accès base.
"""

from decimal import Decimal

import pytest

from projects.engine.simulator_engine import (
    SimulatorLine,
    compute_simulator,
    line_gross_price,
    line_net_price,
    rebalance_lines,
    validate_discount,
)

D = Decimal
NBSP = "\u202f"  # séparateur de milliers de Intl.NumberFormat('fr-FR')


def make_line(id: str, **overrides) -> SimulatorLine:  # noqa: A002
    base = {
        "format_id": "fmt-001",
        "format_label": "Spot 30s",
        "daypart": "PRIME",
        "channel": "GTV1",
        "gross_price_unit": D(100_000),  # DEMO_FICTIF FCFA
        "quantity": 3,
        "discount_pct": D(0),
        "discount_max_pct": D(20),
        "is_locked": False,
        "scoring": None,
    }
    return SimulatorLine(id=id, **{**base, **overrides})


LINE_A = make_line("A", quantity=3)  # net = 300 000
LINE_B = make_line("B", quantity=2)  # net = 200 000
LINE_C = make_line("C", quantity=5, is_locked=True)  # net = 500 000, verrouillée
BUDGET = D(1_000_000)  # DEMO_FICTIF FCFA


def net(lines, line_id):
    return line_net_price(next(line for line in lines if line.id == line_id))


# ── line_net_price / line_gross_price ────────────────────────────────────────
class TestLinePrices:
    def test_sans_remise_net_egale_gross(self):
        assert line_net_price(LINE_A) == 300_000

    def test_avec_remise_10_pour_cent_net_egale_gross_x_0_9(self):
        assert line_net_price(make_line("X", quantity=2, discount_pct=D(10))) == 180_000

    def test_prix_brut_sans_remise(self):
        assert line_gross_price(make_line("X", quantity=2, discount_pct=D(10))) == 200_000

    def test_montants_decimal_exacts(self):
        line = make_line("X", gross_price_unit=D("333.33"), quantity=3, discount_pct=D("7.5"))
        assert line_net_price(line) == D("924.99075")  # 999,99 × 0,925, sans dérive de flottant

    def test_floats_acceptes_en_entree_sans_bruit_binaire(self):
        line = make_line("X", gross_price_unit=0.1, quantity=3, discount_pct=0)
        assert line.gross_price_unit == D("0.1")
        assert line_net_price(line) == D("0.3")


# ── compute_simulator ────────────────────────────────────────────────────────
class TestComputeSimulator:
    def test_calcule_total_net(self):
        assert compute_simulator([LINE_A, LINE_B, LINE_C], BUDGET).total_net == 1_000_000

    def test_is_balanced_quand_total_net_egale_le_budget(self):
        assert compute_simulator([LINE_A, LINE_B, LINE_C], BUDGET).is_balanced is True

    def test_warning_over_budget_si_total_net_depasse_le_budget(self):
        warnings = compute_simulator([LINE_A, LINE_B, LINE_C], 900_000).warnings
        assert any(w.type == "OVER_BUDGET" for w in warnings)

    def test_warning_all_locked_si_toutes_les_lignes_sont_verrouillees(self):
        lines = [make_line("A", is_locked=True), make_line("B", is_locked=True)]
        warnings = compute_simulator(lines, BUDGET).warnings
        assert any(w.type == "ALL_LOCKED" for w in warnings)

    def test_warning_no_lines_si_tableau_vide(self):
        warnings = compute_simulator([], BUDGET).warnings
        assert any(w.type == "NO_LINES" for w in warnings)

    # ── cas propres au port Python ───────────────────────────────────────────
    def test_valeurs_derivees(self):
        computed = compute_simulator([LINE_A, LINE_B], 800_000)
        assert computed.total_gross == 500_000
        assert computed.total_net == computed.total_budget_allocated == 500_000
        assert computed.budget_remaining == 300_000
        assert computed.budget_usage_pct == D("62.5")
        assert computed.is_balanced is False
        assert computed.can_rebalance is True

    def test_message_over_budget_formate_a_la_francaise(self):
        (warning,) = [w for w in compute_simulator([LINE_A, LINE_B, LINE_C], 900_000).warnings]
        assert warning.type == "OVER_BUDGET"
        assert warning.message == f"Dépassement de 100{NBSP}000 FCFA."

    def test_warning_under_budget_sous_80_pour_cent(self):
        warnings = compute_simulator([LINE_A, LINE_B], 800_000).warnings  # 62,5 %
        under = [w for w in warnings if w.type == "UNDER_BUDGET"]
        assert [w.message for w in under] == ["Budget sous-utilisé à 62.5%."]

    def test_pas_de_warning_under_budget_a_exactement_80_pour_cent(self):
        assert not [
            w
            for w in compute_simulator([LINE_A, LINE_B], 625_000).warnings
            if w.type == "UNDER_BUDGET"
        ]

    def test_tolerance_d_un_xaf_sur_l_equilibre(self):
        almost = make_line("X", gross_price_unit=D("100000.5"), quantity=1)
        assert compute_simulator([almost], 100_000).is_balanced is True
        assert compute_simulator([almost], 99_998).is_balanced is False
        assert not [
            w for w in compute_simulator([almost], 100_000).warnings if w.type == "OVER_BUDGET"
        ]

    def test_budget_nul_pas_de_division_par_zero(self):
        computed = compute_simulator([LINE_A], 0)
        assert computed.budget_usage_pct == 0
        assert not [w for w in computed.warnings if w.type == "UNDER_BUDGET"]

    def test_plan_vide_avec_budget(self):
        computed = compute_simulator([], BUDGET)
        assert (computed.total_net, computed.budget_remaining, computed.can_rebalance) == (
            0,
            BUDGET,
            False,
        )
        assert [w.type for w in computed.warnings] == ["NO_LINES", "UNDER_BUDGET"]


# ── rebalance_lines — invariant Σ net ≈ budget_target ────────────────────────
class TestRebalanceLines:
    def test_reequilibrage_simple_augmenter_a_reduit_b(self):
        lines = [LINE_A, LINE_B]  # total = 500 000
        budget = 500_000
        # A s'arrondit à 400 000 (passages entiers) ; B absorbe les 100 000 réels.
        result = rebalance_lines(lines, "A", 350_000, budget)
        assert result is not None
        assert net(result, "A") + net(result, "B") == budget
        assert net(result, "A") == 400_000
        assert net(result, "B") == 100_000

    def test_retourne_none_si_les_passages_entiers_ne_permettent_pas_d_equilibrer(self):
        lines = [LINE_A, make_line("B", gross_price_unit=D(70_000), quantity=2)]
        assert rebalance_lines(lines, "A", 350_000, 440_000) is None

    def test_retourne_none_si_toutes_les_autres_lignes_sont_verrouillees(self):
        assert rebalance_lines([LINE_A, LINE_C], "A", 400_000, BUDGET) is None

    def test_retourne_none_si_le_delta_depasse_la_capacite_des_lignes_libres(self):
        lines = [LINE_A, make_line("B", quantity=1)]  # B net = 100 000
        # augmenter A de 200 000 → B devrait passer à −100 000 (impossible)
        assert rebalance_lines(lines, "A", 500_000, 600_000) is None

    def test_les_lignes_verrouillees_ne_sont_pas_modifiees(self):
        result = rebalance_lines([LINE_A, LINE_B, LINE_C], "A", 350_000, BUDGET)
        assert result is not None
        assert next(line for line in result if line.id == "C").quantity == LINE_C.quantity

    # ── cas propres au port Python ───────────────────────────────────────────
    def test_l_invariant_de_budget_est_respecte_sur_trois_lignes_libres(self):
        lines = [make_line("A", quantity=4), make_line("B", quantity=3), make_line("C", quantity=3)]
        result = rebalance_lines(lines, "A", 600_000, 1_000_000)
        assert result is not None
        assert sum(line_net_price(line) for line in result) == 1_000_000
        assert net(result, "A") == 600_000

    def test_ordre_et_identifiants_conserves(self):
        result = rebalance_lines([LINE_A, LINE_B, LINE_C], "A", 350_000, BUDGET)
        assert [line.id for line in result] == ["A", "B", "C"]

    def test_n_altere_pas_les_lignes_d_entree(self):
        before = [LINE_A, LINE_B]
        rebalance_lines(before, "A", 350_000, 500_000)
        assert (LINE_A.quantity, LINE_B.quantity) == (3, 2)  # dataclasses gelées + replace()

    def test_la_moitie_monte_comme_math_round(self):
        # 250 000 / 100 000 = 2,5 passages → 3 (round() de Python, bancaire, donnerait 2)
        lines = [make_line("A", quantity=1), make_line("B", quantity=4)]
        result = rebalance_lines(lines, "A", 250_000, 500_000)
        assert result is not None and next(line for line in result if line.id == "A").quantity == 3

    def test_remise_prise_en_compte_dans_le_prix_unitaire_effectif(self):
        a = make_line("A", quantity=2, discount_pct=D(10))  # net 180 000, prix effectif 90 000
        b = make_line("B", quantity=3)  # net 300 000
        # A → 3 passages à 90 000 = 270 000 ; B absorbe : 300 000 → 200 000 (2 passages)
        result = rebalance_lines([a, b], "A", 270_000, 470_000)
        assert result is not None
        assert net(result, "A") == 270_000
        assert net(result, "B") == 200_000
        # 480 000 serait inatteignable en passages entiers (B ne peut valoir que 200 000 ou 300 000)
        assert rebalance_lines([a, b], "A", 270_000, 480_000) is None

    @pytest.mark.parametrize("bad", [-1, float("nan"), float("inf"), D("NaN"), D("-5")])
    def test_budget_net_invalide_donne_none(self, bad):
        assert rebalance_lines([LINE_A, LINE_B], "A", bad, 500_000) is None

    def test_ligne_inconnue_donne_none(self):
        assert rebalance_lines([LINE_A, LINE_B], "ZZZ", 300_000, 500_000) is None

    def test_ligne_modifiee_verrouillee_donne_none(self):
        assert rebalance_lines([LINE_C, LINE_B], "C", 300_000, 700_000) is None

    def test_prix_unitaire_nul_ligne_modifiee_budget_inchange_est_accepte(self):
        free = make_line("F", gross_price_unit=D(0), quantity=5)
        result = rebalance_lines([free, LINE_B], "F", 0, 200_000)
        assert result is not None and next(line for line in result if line.id == "F").quantity == 5

    def test_prix_unitaire_nul_ligne_modifiee_budget_different_donne_none(self):
        free = make_line("F", gross_price_unit=D(0), quantity=5)
        assert rebalance_lines([free, LINE_B], "F", 100_000, 300_000) is None

    def test_accepte_un_budget_net_en_float_ou_decimal(self):
        for value in (350_000, 350_000.0, D(350_000)):
            result = rebalance_lines([LINE_A, LINE_B], "A", value, 500_000)
            assert result is not None and net(result, "A") == 400_000


# ── validate_discount ────────────────────────────────────────────────────────
class TestValidateDiscount:
    def test_none_si_remise_dans_les_limites(self):
        assert validate_discount(LINE_A, 15) is None

    def test_warning_si_remise_depasse_le_plafond(self):
        warning = validate_discount(LINE_A, 25)  # plafond = 20
        assert warning is not None
        assert warning.type == "DISCOUNT_EXCEEDED"

    def test_message_et_ligne_concernee(self):
        warning = validate_discount(LINE_A, 25)
        assert warning.line_id == "A"
        assert warning.message == 'Remise 25% dépasse le plafond autorisé de 20% pour "Spot 30s".'

    def test_remise_egale_au_plafond_acceptee(self):
        assert validate_discount(LINE_A, 20) is None

    def test_remise_decimale_affichee_sans_zero_parasite(self):
        assert "Remise 20.5%" in validate_discount(LINE_A, D("20.50")).message
