# backend/projects/engine/simulation_calculator.py
"""Modèle de calcul complet du simulateur (§6.3 CDCF) — port FIDÈLE de ``simulationCalculator.ts``.

Formules (1) à (5) du CDCF avec précision décimale stricte (ENF-13) :

1. coût brut   = tarif de base × passages × coef. tranche × coef. saisonnalité
2. remise      = meilleur palier de volume (ou meilleure remise conditionnelle)
3. totaux      = Σ coûts nets, TVA, écart au budget
4. indicateurs = contacts, GRP, CPM (seulement si l'audience est connue)

Mêmes entrées, mêmes sorties, mêmes arrondis que la version TypeScript. Les montants sont
manipulés en **centimes entiers** (comme l'original) et exposés en ``Decimal`` : aucun ``float``
n'entre dans un calcul d'argent (tâche M5). ``Math.round`` (la moitié monte) est reproduit par
``core.numeric.js_round_decimal``.

Particularités du TypeScript reproduites telles quelles (à confirmer avec GTV) :

* ``compute_taux_remise`` applique TOUJOURS la meilleure remise « conditionnelle » de la liste :
  l'appelant ne doit lui passer que les règles dont les conditions sont remplies ;
* une ligne sans données de référence est mise à 0 avec le drapeau de ligne
  ``AUDIENCE_NON_COMMUNIQUEE``, mais ce drapeau n'est PAS remonté dans ``data_flags`` global.

Le moteur est PUR (aucun accès base) : l'appelant fournit les données de référence.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Literal

from core.numeric import Number, js_round_decimal, to_decimal

SimulationFlag = Literal[
    "AUDIENCE_NON_COMMUNIQUEE", "COEF_TRANCHE_ABSENT", "COEF_SAISONNALITE_ABSENT"
]
BudgetStatus = Literal["within", "over_soft", "over_hard"]  # ≤ 100 % / 100–110 % / > 110 %

DISCLAIMER = "Estimation indicative non contractuelle, soumise à validation de la régie GTV."

_HUNDRED = Decimal(100)
_ZERO = Decimal(0)


# ── Types ────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class SimulationLineInput:
    format_id: str
    support_id: str
    daypart: str  # PRIME / DAY / NUIT / WEEKEND
    duration_sec: int
    quantity: int  # entier ≥ min_order
    period_start: str  # date ISO
    period_end: str  # date ISO
    is_locked: bool = False


@dataclass(frozen=True)
class DiscountRule:
    type: Literal["volume", "conditional"]
    threshold_qty: int
    rate_pct: Decimal

    def __post_init__(self) -> None:
        object.__setattr__(self, "rate_pct", to_decimal(self.rate_pct))


@dataclass(frozen=True)
class LineReferenceData:
    """Données de référence d'une ligne (``RateCardLine`` + ``Coefficient`` + audience)."""

    tarif_base: Decimal  # prix unitaire brut HT (grille validée)
    min_order: int
    coef_tranche: Decimal | None  # coefficient type='daypart'
    coef_saisonnalite: Decimal | None  # coefficient type='seasonality'
    discount_rules: Sequence[DiscountRule] = ()
    audience_absolue: Decimal | None = None  # contacts absolus par passage
    part_audience_pct: Decimal | None = None  # part d'audience % pour le GRP

    def __post_init__(self) -> None:
        for name in (
            "tarif_base",
            "coef_tranche",
            "coef_saisonnalite",
            "audience_absolue",
            "part_audience_pct",
        ):
            object.__setattr__(self, name, to_decimal(getattr(self, name)))


@dataclass
class SimulationLineOutput:
    format_id: str
    cout_brut_centimes: int
    taux_remise: Decimal  # 0 à 1
    cout_net_centimes: int
    cout_brut_ht: Decimal  # affiché (÷100)
    cout_net_ht: Decimal  # affiché (÷100)
    weight_pct: Decimal  # poids dans le total
    contacts: Decimal | None  # None si données absentes
    grp: Decimal | None
    data_flags: list[str] = field(default_factory=list)


@dataclass
class SimulationTotals:
    total_ht: Decimal
    total_ttc: Decimal
    budget_gap: Decimal  # total_ht − budget_target (négatif = sous budget)
    budget_status: BudgetStatus


@dataclass
class MediaKpis:
    grp_total: Decimal | None
    cpm_total: Decimal | None
    total_contacts: Decimal | None


@dataclass
class SimulationOutput:
    lines: list[SimulationLineOutput]
    total_ht: Decimal
    tva_rate: Decimal
    total_ttc: Decimal
    budget_gap: Decimal
    budget_status: BudgetStatus
    grp_total: Decimal | None
    cpm_total: Decimal | None
    total_contacts: Decimal | None
    data_flags: list[str]
    disclaimer: str = DISCLAIMER

    def to_dict(self) -> dict[str, Any]:
        """Dict snake_case ; les montants restent des ``Decimal`` (à sérialiser par la couche API)."""
        return {
            "lines": [vars(line) | {"data_flags": list(line.data_flags)} for line in self.lines],
            "total_ht": self.total_ht,
            "tva_rate": self.tva_rate,
            "total_ttc": self.total_ttc,
            "budget_gap": self.budget_gap,
            "budget_status": self.budget_status,
            "grp_total": self.grp_total,
            "cpm_total": self.cpm_total,
            "total_contacts": self.total_contacts,
            "data_flags": list(self.data_flags),
            "disclaimer": self.disclaimer,
        }


# ── Formule (1) — coût brut d'une ligne ──────────────────────────────────────
def compute_cout_brut(
    tarif_base: Number,
    quantity: Number,
    coef_tranche: Number | None,
    coef_saisonnalite: Number | None,
) -> tuple[int, list[str]]:
    """Coût brut en CENTIMES (entier) et drapeaux. Coefficients absents → 1.0 + drapeau.

    ``CoutBrut = TarifBase × NbPassages × CoefTranche × CoefSaisonnalite``
    """
    flags: list[str] = []

    ct = to_decimal(coef_tranche)
    if ct is None:
        flags.append("COEF_TRANCHE_ABSENT")
        ct = Decimal(1)
    cs = to_decimal(coef_saisonnalite)
    if cs is None:
        flags.append("COEF_SAISONNALITE_ABSENT")
        cs = Decimal(1)

    # Calcul en centimes pour éviter les erreurs de flottants (ENF-13)
    tarif_centimes = js_round_decimal(to_decimal(tarif_base) * _HUNDRED)
    cout_brut_centimes = js_round_decimal(tarif_centimes * to_decimal(quantity) * ct * cs)
    return cout_brut_centimes, flags


# ── Formule (2) — remises applicables (RG-05) ────────────────────────────────
def compute_taux_remise(quantity: Number, discount_rules: Sequence[DiscountRule]) -> Decimal:
    """Taux de remise (0 à 1). Seules les remises de la grille validée s'appliquent (RG-05)."""
    if len(discount_rules) == 0:
        return _ZERO

    quantity = to_decimal(quantity)

    # Remises volume : le palier le plus élevé applicable
    volume_rules = sorted(
        (r for r in discount_rules if r.type == "volume" and quantity >= r.threshold_qty),
        key=lambda r: r.threshold_qty,
        reverse=True,
    )
    best_volume_rate = volume_rules[0].rate_pct if volume_rules else _ZERO

    # Remises conditionnelles : évaluées séparément, non cumulables par défaut
    conditional_rates = [r.rate_pct for r in discount_rules if r.type == "conditional"]
    best_conditional_rate = max(conditional_rates) if conditional_rates else _ZERO

    # Le meilleur taux (non cumulable sauf règle explicite dans la grille)
    return max(best_volume_rate, best_conditional_rate) / _HUNDRED


# ── Formule (3) — totaux ─────────────────────────────────────────────────────
def compute_totals(
    lines: Iterable[SimulationLineOutput], tva_rate: Number, budget_target: Number
) -> SimulationTotals:
    tva_rate = to_decimal(tva_rate)
    budget_target = to_decimal(budget_target)

    # Somme en centimes pour la précision
    total_ht_centimes = sum(line.cout_net_centimes for line in lines)
    total_ht = Decimal(total_ht_centimes) / _HUNDRED

    tva = Decimal(js_round_decimal(total_ht_centimes * tva_rate)) / _HUNDRED
    total_ttc = total_ht + tva

    budget_gap = total_ht - budget_target
    ratio = total_ht / budget_target if budget_target > 0 else _ZERO
    if ratio <= 1:
        status: BudgetStatus = "within"
    elif ratio <= Decimal("1.10"):
        status = "over_soft"
    else:
        status = "over_hard"

    return SimulationTotals(total_ht, total_ttc, budget_gap, status)


# ── Formule (4) — indicateurs média ──────────────────────────────────────────
def compute_media_kpis(lines: Sequence[SimulationLineOutput]) -> MediaKpis:
    """Calculés SEULEMENT si l'audience validée est disponible pour toutes les lignes (§6.3)."""
    all_have_contacts = all(line.contacts is not None for line in lines)
    all_have_grp = all(line.grp is not None for line in lines)

    if not all_have_contacts:
        return MediaKpis(None, None, None)

    total_contacts = sum((line.contacts for line in lines), _ZERO)
    grp_total = sum((line.grp for line in lines), _ZERO) if all_have_grp else None
    total_ht = sum((line.cout_net_ht for line in lines), _ZERO)
    cpm_total = (total_ht / total_contacts) * 1000 if total_contacts > 0 else None

    return MediaKpis(grp_total, cpm_total, total_contacts)


# ── Fonction principale ──────────────────────────────────────────────────────
def compute_simulation(
    line_inputs: Sequence[SimulationLineInput],
    reference_data: Mapping[str, LineReferenceData],  # clé : format_id
    budget_target: Number,
    tva_rate: Number,
) -> SimulationOutput:
    all_flags: dict[str, None] = {}  # ensemble ordonné (comme Set en JS)
    tva_rate = to_decimal(tva_rate)

    def build_line(line_input: SimulationLineInput) -> SimulationLineOutput:
        ref = reference_data.get(line_input.format_id)
        if ref is None:
            # Format sans données de référence → ligne à 0 avec drapeau (non remonté globalement)
            return _build_empty_line(line_input.format_id)

        # (1) Coût brut
        cout_brut_centimes, brut_flags = compute_cout_brut(
            ref.tarif_base, line_input.quantity, ref.coef_tranche, ref.coef_saisonnalite
        )
        all_flags.update(dict.fromkeys(brut_flags))

        # (2) Remises
        taux_remise = compute_taux_remise(line_input.quantity, ref.discount_rules)
        cout_net_centimes = js_round_decimal(Decimal(cout_brut_centimes) * (1 - taux_remise))

        # (4) Indicateurs média
        contacts: Decimal | None = None
        grp: Decimal | None = None
        line_flags = list(brut_flags)

        quantity = to_decimal(line_input.quantity)
        if ref.audience_absolue is not None:
            contacts = ref.audience_absolue * quantity
        else:
            line_flags.append("AUDIENCE_NON_COMMUNIQUEE")
            all_flags["AUDIENCE_NON_COMMUNIQUEE"] = None

        if ref.part_audience_pct is not None:
            grp = ref.part_audience_pct * quantity

        return SimulationLineOutput(
            format_id=line_input.format_id,
            cout_brut_centimes=cout_brut_centimes,
            taux_remise=taux_remise,
            cout_net_centimes=cout_net_centimes,
            cout_brut_ht=Decimal(cout_brut_centimes) / _HUNDRED,
            cout_net_ht=Decimal(cout_net_centimes) / _HUNDRED,
            weight_pct=_ZERO,  # calculé après
            contacts=contacts,
            grp=grp,
            data_flags=line_flags,
        )

    line_outputs = [build_line(line_input) for line_input in line_inputs]

    # Poids de chaque ligne (une fois tous les totaux connus), arrondis à 2 décimales
    total_net_centimes = sum(line.cout_net_centimes for line in line_outputs)
    for line in line_outputs:
        line.weight_pct = (
            Decimal(js_round_decimal(Decimal(line.cout_net_centimes) / total_net_centimes * 10000))
            / _HUNDRED
            if total_net_centimes > 0
            else _ZERO
        )

    # (3) Totaux
    totals = compute_totals(line_outputs, tva_rate, budget_target)

    # (4) KPIs globaux
    kpis = compute_media_kpis(line_outputs)

    return SimulationOutput(
        lines=line_outputs,
        total_ht=totals.total_ht,
        tva_rate=tva_rate,
        total_ttc=totals.total_ttc,
        budget_gap=totals.budget_gap,
        budget_status=totals.budget_status,
        grp_total=kpis.grp_total,
        cpm_total=kpis.cpm_total,
        total_contacts=kpis.total_contacts,
        data_flags=list(all_flags),
    )


# ── Utilitaires ──────────────────────────────────────────────────────────────
def _build_empty_line(format_id: str) -> SimulationLineOutput:
    return SimulationLineOutput(
        format_id=format_id,
        cout_brut_centimes=0,
        taux_remise=_ZERO,
        cout_net_centimes=0,
        cout_brut_ht=_ZERO,
        cout_net_ht=_ZERO,
        weight_pct=_ZERO,
        contacts=None,
        grp=None,
        data_flags=["AUDIENCE_NON_COMMUNIQUEE"],
    )
