# backend/scoring/engine/scoring_engine.py
"""Moteur de scoring de l'Assistant de Campagne — port FIDÈLE de ``scoringEngine.ts``.

Weighted Scoring Model à 4 critères (affinité, couverture, efficacité, disponibilité) avec mode
dégradé : un critère sans donnée est exclu et son poids est redistribué proportionnellement
aux critères actifs (Σ poids finaux = 1).

Mêmes entrées, mêmes sorties, mêmes arrondis que la version TypeScript :
* les scores sont des ``float`` (comme les ``number`` JavaScript) : ce ne sont pas des montants ;
* ``Math.round`` de JavaScript arrondit la moitié vers +∞, ce que ``round()`` de Python (arrondi
  bancaire) ne fait pas : ``_round`` reproduit le comportement JavaScript.

Le moteur est PUR (aucun accès base) : voir ``scoring/services.py`` pour l'alimenter.
"""

import math
from dataclasses import dataclass

CRITERIA = ("affinite", "reach", "efficacite", "dispo")

# Poids par défaut, utilisés seulement si aucun ScoringWeightSet actif n'est exploitable (M8).
DEFAULT_WEIGHTS: dict[str, float] = {
    "affinite": 0.40,
    "reach": 0.30,
    "efficacite": 0.20,
    "dispo": 0.10,
}

# CPM de référence pour normaliser l'efficacité budgétaire [À REMPLIR PAR GTV].
# NaN force le mode dégradé tant que ce n'est pas configuré (comportement de la version TS).
CPM_REF_CONFIG: float = math.nan


@dataclass(frozen=True)
class RateLine:
    gross_price: float
    is_negotiable: bool


@dataclass(frozen=True)
class Audience:
    affinity_index: float | None
    reach_pct: float | None
    grp: float | None
    period_end: str | None  # date ISO (AAAA-MM-JJ)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _round(value: float, decimals: int) -> float:
    """Équivalent de ``Math.round(value * 10 ** d) / 10 ** d`` en JavaScript."""
    factor = 10**decimals
    return math.floor(value * factor + 0.5) / factor


def _finite(value: float | None) -> bool:
    return value is not None and math.isfinite(value)


def _score_affinite(affinity_index: float | None) -> float | None:
    """Index base 100 : plage [50, 150] -> [0, 1] (100 = neutre = 0.5)."""
    if not _finite(affinity_index):
        return None
    return _clamp((affinity_index - 50) / 100, 0, 1)


def _score_reach(reach_pct: float | None) -> float | None:
    if not _finite(reach_pct):
        return None
    return _clamp(reach_pct / 100, 0, 1)


def _score_efficacite(gross_price: float, grp: float | None, cpm_ref: float) -> float | None:
    """CPM implicite inversé par rapport à la référence GTV."""
    if not math.isfinite(gross_price) or not _finite(grp) or grp <= 0:
        return None
    if not math.isfinite(cpm_ref) or cpm_ref <= 0:
        return None
    return _clamp(1 - (gross_price / grp) / cpm_ref, 0, 1)


def _score_dispo(is_negotiable: bool) -> float:
    """Négociable = 1.0 ; rigide = 0.5 (valide, donc jamais pénalisé à 0)."""
    return 1.0 if is_negotiable else 0.5


def _redistribute_weights(
    scores: dict[str, float | None], weights: dict[str, float]
) -> dict[str, float]:
    active = [k for k in weights if scores.get(k) is not None]
    total = sum(weights[k] for k in active)
    return {k: _round(weights[k] / total, 6) if k in active and total > 0 else 0 for k in weights}


_REASON_LABELS = {
    "affinite": "Affinité cible prise en compte",
    "reach": "Couverture de l’audience prise en compte",
    "efficacite": "Efficacité budgétaire prise en compte",
    "dispo": "Disponibilité tarifaire prise en compte",
}


def score_campaign_option(
    rate_line: RateLine | None,
    audience: Audience | None,
    weights: dict[str, float] | None = None,
    *,
    cpm_ref: float | None = None,
) -> dict:
    """Score d'une option (format × tranche × canal). Retourne un dict en snake_case.

    ``rate_line`` absent = bloquant dur (mode ``INDISPONIBLE``, score ``None``).
    """
    weights = weights or DEFAULT_WEIGHTS
    cpm_ref = CPM_REF_CONFIG if cpm_ref is None else cpm_ref

    if rate_line is None:
        return {
            "score": None,
            "mode": "INDISPONIBLE",
            "missing_criteria": list(CRITERIA),
            "detail": {k: {"score": None, "weight": 0, "raw_value": None} for k in CRITERIA},
            "data_freshness": None,
            "reasons": ["Tarif indisponible pour cette combinaison tarifaire"],
        }

    scores: dict[str, float | None] = {
        "affinite": _score_affinite(audience.affinity_index if audience else None),
        "reach": _score_reach(audience.reach_pct if audience else None),
        "efficacite": _score_efficacite(
            rate_line.gross_price, audience.grp if audience else None, cpm_ref
        ),
        "dispo": _score_dispo(rate_line.is_negotiable),  # toujours calculable
    }
    missing = [k for k in CRITERIA if scores[k] is None]
    audience_criteria_missing = all(scores[k] is None for k in ("affinite", "reach", "efficacite"))

    final_weights = _redistribute_weights(scores, {k: weights[k] for k in CRITERIA})
    total = sum(final_weights[k] * s for k in CRITERIA if (s := scores[k]) is not None)

    raw_values = {
        "affinite": audience.affinity_index if audience else None,
        "reach": audience.reach_pct if audience else None,
        "efficacite": audience.grp if audience else None,
        "dispo": 1 if rate_line.is_negotiable else 0,
    }
    detail = {
        k: {"score": scores[k], "weight": final_weights[k], "raw_value": raw_values[k]}
        for k in CRITERIA
    }

    if audience_criteria_missing:
        mode = "DÉGRADÉ_TOTAL"
    elif missing:
        mode = "DÉGRADÉ_PARTIEL"
    else:
        mode = "COMPLET"

    active = [k for k in CRITERIA if scores[k] is not None]
    top3 = sorted(active, key=lambda k: final_weights[k] * scores[k], reverse=True)[:3]

    return {
        "score": _round(total * 100, 1),
        "mode": mode,
        "missing_criteria": missing,
        "detail": detail,
        "data_freshness": audience.period_end if audience else None,
        "reasons": [_REASON_LABELS[k] for k in top3],
    }
