# backend/scoring/engine/scoring_engine_full.py
"""Moteur de scoring complet (6 critères C1→C6) — port FIDÈLE de ``scoringEngineFull.ts``.

Conforme au CDCF §5.3 : déterministe, explicable, paramétrable en back-office.

* ``apply_elimination_filters`` : filtres éliminatoires appliqués avant le scoring ;
* ``score_campaign_option_full`` : score 0–100 d'un format candidat, avec ses 6 critères ;
* ``recommend`` : classe N candidats (EX-A01 déterminisme, EX-A05 pas de résultat vide).

Mêmes entrées, mêmes sorties, mêmes arrondis que la version TypeScript :

* les **montants** (prix unitaire, budget, coût d'entrée) sont des ``Decimal`` (tâche M5) ;
* les **scores** sont des ``float`` : ce sont des ratios, pas de l'argent (comme ``number`` en JS) ;
* ``Math.round`` de JavaScript arrondit la moitié vers +∞ : voir ``core.numeric.js_round``.

Le moteur est PUR (aucun accès base). Les poids viennent d'un ``ScoringWeightSet`` actif, jamais
codés en dur (tâche M8) : ``FullWeightSet.from_model`` construit l'entrée depuis le modèle.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Literal

from core.numeric import fmt_number, fr_number, is_finite, js_round, js_round_decimal, to_decimal

# ── Types d'entrée ───────────────────────────────────────────────────────────
CampaignObjective = Literal[
    "NOTORIETE", "TRAFIC", "LANCEMENT", "PROMOTION",
    "IMAGE", "SENSIBILISATION", "RECRUTEMENT", "EVENEMENT",
]  # fmt: skip
FormatCategory = Literal["SPOT", "PARRAINAGE", "HABILLAGE", "BANDEAU", "DIGITAL", "COMMUNIQUE"]
Daypart = Literal["PRIME", "DAY", "NUIT", "WEEKEND"]
ScoringFlag = Literal["AUDIENCE_NON_COMMUNIQUEE", "AFFINITE_NON_COMMUNIQUEE", "DONNEE_PARTIELLE"]

CRITERIA: tuple[str, ...] = ("C1", "C2", "C3", "C4", "C5", "C6")
NEUTRAL_VALUE = 0.5  # §5.3 : une donnée absente est neutralisée, jamais pénalisée


@dataclass(frozen=True)
class CampaignBrief:
    """Réponses normalisées du questionnaire (§5.2)."""

    objective: str  # CampaignObjective
    target_segment: str  # ex. FEMMES_25_49
    budget_ht: Decimal  # budget indicatif HT en FCFA
    flexibility: Decimal  # 0 (strict) / 0.10 / 0.20
    period_start: str  # date ISO
    period_end: str  # date ISO
    sector_code: str  # ex. BRASSERIE, TELECOM
    wants_exclusivity: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "budget_ht", to_decimal(self.budget_ht))
        object.__setattr__(self, "flexibility", to_decimal(self.flexibility))


@dataclass(frozen=True)
class ScoringCandidate:
    """Format candidat enrichi pour le scoring."""

    format_id: str
    format_category: str  # FormatCategory
    channel: str
    daypart: str  # Daypart
    gross_price_unit: Decimal  # prix unitaire brut (grille validée)
    min_order: int  # minimum de commande
    lead_time_days: float  # délai de livraison créative
    is_published: bool
    # Données d'audience (None → mode dégradé)
    affinity_index: float | None = None  # base 100
    reach_pct: float | None = None
    grp: float | None = None
    # Contexte éditorial
    sector_affinities: tuple[str, ...] = ()
    sector_exclusions: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "gross_price_unit", to_decimal(self.gross_price_unit))
        object.__setattr__(self, "sector_affinities", tuple(self.sector_affinities))
        object.__setattr__(self, "sector_exclusions", tuple(self.sector_exclusions))


@dataclass(frozen=True)
class FullWeightSet:
    """Jeu de pondérations (``scoring.ScoringWeightSet``) pour le moteur complet."""

    id: str
    version_label: str
    weights: Mapping[str, float]  # clés C1…C6
    objective_matrix: Mapping[str, Mapping[str, float]]  # objectif × catégorie de format (C1)
    repetition_targets: Mapping[str, float]  # passages recommandés par objectif (C5)

    @classmethod
    def from_model(cls, weight_set: Any) -> FullWeightSet:
        """Construit l'entrée depuis un ``scoring.models.ScoringWeightSet`` (M8)."""
        return cls(
            id=str(weight_set.id),
            version_label=weight_set.version_label,
            weights=weight_set.weights,
            objective_matrix=weight_set.objective_matrix,
            repetition_targets=weight_set.repetition_targets,
        )


# ── Types de sortie ──────────────────────────────────────────────────────────
@dataclass
class CriterionScore:
    value: float | None  # None = donnée absente
    weight: float  # poids final après redistribution
    is_neutral: bool  # True si donnée absente
    label: str  # libellé pour l'affichage


@dataclass
class ScoringResultFull:
    format_id: str
    score: float  # 0–100
    rank: int
    is_excluded: bool
    criteria_scores: dict[str, CriterionScore]
    reasons: list[str]  # top 3 en langage naturel (EX-A04)
    flags: list[str]  # données manquantes (EX-A03)
    exclusion_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Dict snake_case (camelisé à la sortie de l'API par le renderer)."""
        return {
            "format_id": self.format_id,
            "score": self.score,
            "rank": self.rank,
            "is_excluded": self.is_excluded,
            "exclusion_reason": self.exclusion_reason,
            "criteria_scores": {
                k: {
                    "value": c.value,
                    "weight": c.weight,
                    "is_neutral": c.is_neutral,
                    "label": c.label,
                }
                for k, c in self.criteria_scores.items()
            },
            "reasons": list(self.reasons),
            "flags": list(self.flags),
        }


@dataclass(frozen=True)
class EliminationResult:
    passed: bool
    reason: str | None = None


@dataclass
class Recommendation:
    results: list[ScoringResultFull] = field(default_factory=list)
    has_assouplissement: bool = False
    assouplissement_message: str | None = None


# ── Filtres éliminatoires (§5.3) ─────────────────────────────────────────────
def _entry_cost(candidate: ScoringCandidate) -> Decimal:
    return candidate.gross_price_unit * candidate.min_order


def apply_elimination_filters(
    candidate: ScoringCandidate, brief: CampaignBrief, campaign_duration_days: float
) -> EliminationResult:
    if not candidate.is_published:
        return EliminationResult(False, "Format non publié")

    # Délai de livraison incompatible avec la période
    if candidate.lead_time_days >= campaign_duration_days:
        return EliminationResult(
            False,
            f"Délai de livraison ({fmt_number(candidate.lead_time_days)}j) "
            "incompatible avec la durée de campagne",
        )

    # Secteur interdit ou incompatible
    if brief.sector_code in candidate.sector_exclusions:
        return EliminationResult(
            False, f"Incompatibilité sectorielle déclarée : {brief.sector_code}"
        )

    # L'exclusivité sectorielle est appliquée au niveau du catalogue, pas ici.

    # Coût d'entrée > budget × (1 + flexibilité) → exclu
    budget_max = brief.budget_ht * (1 + brief.flexibility)
    cost = _entry_cost(candidate)
    if cost > budget_max:
        return EliminationResult(
            False,
            f"Coût d'entrée ({fmt_number(cost)} FCFA) dépasse le budget maximum "
            f"({js_round_decimal(budget_max)} FCFA)",
        )

    return EliminationResult(True)


# ── Les 6 critères ───────────────────────────────────────────────────────────
def _score_c1(
    candidate: ScoringCandidate, brief: CampaignBrief, matrix: Mapping[str, Mapping[str, float]]
) -> CriterionScore:
    """C1 — adéquation à l'objectif (matrice objectif × catégorie, éditée en back-office)."""
    row = matrix.get(brief.objective)
    raw = row.get(candidate.format_category) if row is not None else None
    is_neutral = raw is None
    value = NEUTRAL_VALUE if raw is None else raw
    return CriterionScore(
        value=value,
        weight=0,
        is_neutral=is_neutral,
        label=(
            "Adéquation à l'objectif non définie pour ce format"
            if is_neutral
            else f'Adéquation à l\'objectif "{brief.objective}" : {int(js_round(value * 100))}%'
        ),
    )


def _score_c2(candidate: ScoringCandidate) -> CriterionScore:
    """C2 — adéquation à la cible (indice d'affinité, base 100).

    Absent → neutralité 0.5 + drapeau AUDIENCE_NON_COMMUNIQUEE (§5.3 : neutralité, pas pénalité).
    """
    if candidate.affinity_index is None:
        return CriterionScore(0.5, 0, True, "Audience non communiquée par la régie")
    # Normalisation : base 100 → [0, 1], plage [50, 150]
    value = max(0, min(1, (candidate.affinity_index - 50) / 100))
    return CriterionScore(
        value,
        0,
        False,
        f"Affinité cible : indice {fmt_number(candidate.affinity_index)} (base 100)",
    )


def _score_c3(candidate: ScoringCandidate, brief: CampaignBrief) -> CriterionScore:
    """C3 — compatibilité budgétaire : 1 si coût d'entrée ≤ budget, décroissance linéaire jusqu'à 0
    au-delà de budget × (1 + flexibilité)."""
    cost = _entry_cost(candidate)
    budget = brief.budget_ht
    budget_max = budget * (1 + brief.flexibility)

    if not cost.is_finite() or not budget.is_finite() or budget <= 0 or budget_max <= budget:
        return CriterionScore(
            None, 0, True, "Compatibilité budgétaire non calculable avec les données disponibles"
        )

    if cost <= budget:
        value = 1.0
    elif cost <= budget_max:
        # Décroissance linéaire entre budget et budget_max
        value = float(1 - (cost - budget) / (budget_max - budget))
    else:
        value = 0.0  # ne devrait pas arriver (filtre éliminatoire)

    return CriterionScore(
        value,
        0,
        False,
        "Accessible dans votre budget"
        if value == 1
        else f"Accessible avec une flexibilité de {int(js_round(float(brief.flexibility) * 100))}%",
    )


def _score_c4(candidate: ScoringCandidate, campaign_duration_days: float) -> CriterionScore:
    """C4 — disponibilité sur la période : confirme la disponibilité après filtrage."""
    if (
        not is_finite(candidate.lead_time_days)
        or not is_finite(campaign_duration_days)
        or campaign_duration_days <= 0
    ):
        return CriterionScore(None, 0, True, "Disponibilité sur la période non communiquée")
    value = 1.0 if candidate.lead_time_days < campaign_duration_days else 0.0
    return CriterionScore(
        value,
        0,
        False,
        "Disponible sur votre période de campagne"
        if value == 1
        else "Délai de livraison incompatible",
    )


def _score_c5(
    candidate: ScoringCandidate, brief: CampaignBrief, repetition_targets: Mapping[str, float]
) -> CriterionScore:
    """C5 — potentiel de répétition : passages finançables / passages recommandés, plafonné à 1."""
    unit_price = candidate.gross_price_unit  # brut, sans remise à ce stade
    if (
        not unit_price.is_finite()
        or unit_price <= 0
        or not brief.budget_ht.is_finite()
        or brief.budget_ht <= 0
    ):
        return CriterionScore(
            None, 0, True, "Potentiel de répétition non calculable avec les données disponibles"
        )
    passages_financables = int(brief.budget_ht // unit_price)  # Math.floor
    passages_cibles = repetition_targets.get(brief.objective)
    if not is_finite(passages_cibles) or passages_cibles <= 0:
        return CriterionScore(None, 0, True, "Nombre de passages recommandé non communiqué")
    value = min(1.0, passages_financables / passages_cibles)
    return CriterionScore(
        value,
        0,
        False,
        f"{passages_financables} passages finançables sur {fmt_number(passages_cibles)} "
        "recommandés pour cet objectif",
    )


def _score_c6(candidate: ScoringCandidate, brief: CampaignBrief) -> CriterionScore:
    """C6 — contexte éditorial et sectoriel : bonus si affinité secteur × programme."""
    has_affinity = brief.sector_code in candidate.sector_affinities
    return CriterionScore(
        value=1.0 if has_affinity else 0.5,  # neutre si pas d'affinité déclarée
        weight=0,
        is_neutral=not has_affinity,
        label=(
            f"Affinité éditoriale avec le secteur {brief.sector_code}"
            if has_affinity
            else "Contexte éditorial neutre pour ce secteur"
        ),
    )


# ── Fonction principale ──────────────────────────────────────────────────────
def score_campaign_option_full(
    candidate: ScoringCandidate,
    brief: CampaignBrief,
    weight_set: FullWeightSet,
    campaign_duration_days: float,
) -> ScoringResultFull:
    elimination = apply_elimination_filters(candidate, brief, campaign_duration_days)
    if not elimination.passed:
        return _build_excluded_result(candidate.format_id, elimination.reason)

    raw: dict[str, CriterionScore] = {
        "C1": _score_c1(candidate, brief, weight_set.objective_matrix),
        "C2": _score_c2(candidate),
        "C3": _score_c3(candidate, brief),
        "C4": _score_c4(candidate, campaign_duration_days),
        "C5": _score_c5(candidate, brief, weight_set.repetition_targets),
        "C6": _score_c6(candidate, brief),
    }

    # Injection des poids du weight_set et redistribution des critères absents (M8)
    def weight_of(key: str) -> float:
        return weight_set.weights.get(key)

    active = [
        k
        for k in CRITERIA
        if raw[k].value is not None
        and not raw[k].is_neutral
        and is_finite(weight_of(k))
        and weight_of(k) > 0
    ]
    active_weight_sum = sum(weight_of(k) for k in active)

    for k in CRITERIA:
        raw[k].weight = (
            weight_of(k) / active_weight_sum if k in active and active_weight_sum > 0 else 0
        )

    score = 100 * sum(raw[k].weight * raw[k].value for k in active) if active_weight_sum > 0 else 0

    # Drapeaux de données manquantes
    flags: list[str] = []
    if raw["C2"].is_neutral:
        flags.append("AUDIENCE_NON_COMMUNIQUEE")
    if raw["C1"].is_neutral:
        flags.append("DONNEE_PARTIELLE")

    # Top 3 raisons : critères les plus contributeurs (tri stable, comme Array.sort en JS)
    ranked = sorted(
        CRITERIA,
        key=lambda k: raw[k].weight * (raw[k].value if raw[k].value is not None else 0),
        reverse=True,
    )
    reasons = [raw[k].label for k in ranked[:3]]

    return ScoringResultFull(
        format_id=candidate.format_id,
        score=js_round(score, 1),
        rank=0,  # assigné après tri
        is_excluded=False,
        criteria_scores=raw,
        reasons=reasons,
        flags=flags,
    )


def recommend(
    candidates: Iterable[ScoringCandidate],
    brief: CampaignBrief,
    weight_set: FullWeightSet,
    campaign_duration_days: float,
) -> Recommendation:
    """Recommande et classe N formats pour un brief donné (EX-A01, EX-A05)."""
    results = [
        score_campaign_option_full(c, brief, weight_set, campaign_duration_days) for c in candidates
    ]

    eligible = sorted(
        (r for r in results if not r.is_excluded), key=lambda r: r.score, reverse=True
    )
    for index, result in enumerate(eligible, start=1):
        result.rank = index

    # EX-A05 : aucun résultat → assouplissement explicite plutôt qu'une liste vide muette
    if not eligible:
        return Recommendation([], True, _build_assouplissement_message(brief))
    return Recommendation(eligible, False, None)


# ── Utilitaires ──────────────────────────────────────────────────────────────
def _build_excluded_result(format_id: str, reason: str) -> ScoringResultFull:
    def neutral() -> CriterionScore:
        return CriterionScore(None, 0, True, reason)

    return ScoringResultFull(
        format_id=format_id,
        score=0.0,
        rank=0,
        is_excluded=True,
        exclusion_reason=reason,
        criteria_scores={k: neutral() for k in CRITERIA},
        reasons=[reason],
        flags=[],
    )


def _build_assouplissement_message(brief: CampaignBrief) -> str:
    """EX-A05 — pistes concrètes si aucun format ne passe les filtres."""
    suggestions: list[str] = []
    if brief.flexibility < Decimal("0.20"):
        suggestions.append(
            "augmenter la flexibilité budgétaire à ±20% "
            f"(budget actuel : {fr_number(brief.budget_ht, 3)} FCFA)"
        )
    suggestions.append("élargir la période de campagne pour inclure plus de formats disponibles")
    suggestions.append("contacter directement la régie pour une offre sur mesure")
    return (
        "Aucun format ne correspond exactement à vos critères. "
        f"Vous pourriez : {' · '.join(suggestions)}."
    )
