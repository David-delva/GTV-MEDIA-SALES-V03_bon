# backend/scoring/services.py
"""Alimente le moteur de scoring avec les données de la base (tâches J9, M7, M8)."""

import math
from collections.abc import Iterable
from typing import Any

from audience.models import AudienceDataset
from pricing.models import RateCard, RateCardLine

from .engine.scoring_engine import (
    CRITERIA,
    DEFAULT_WEIGHTS,
    Audience,
    RateLine,
    score_campaign_option,
)
from .models import ScoringWeightSet


def active_weights() -> dict[str, float]:
    """M8 — poids du ``ScoringWeightSet`` actif. Repli sur ``DEFAULT_WEIGHTS`` (comme le moteur
    TS) si aucune version n'est active ou si elle ne définit pas les 4 critères du moteur
    simple (le jeu de poids C1→C6 du moteur complet a d'autres clés)."""
    weight_set = ScoringWeightSet.objects.filter(is_active=True).first()
    raw = weight_set.weights if weight_set and isinstance(weight_set.weights, dict) else {}
    try:
        weights = {k: float(raw[k]) for k in CRITERIA}
    except (KeyError, TypeError, ValueError):
        return dict(DEFAULT_WEIGHTS)
    if not all(math.isfinite(w) and w >= 0 for w in weights.values()):
        return dict(DEFAULT_WEIGHTS)
    return weights


def _float(value) -> float | None:
    return None if value is None else float(value)


def score_options(
    options: Iterable[dict[str, Any]], target_segment: str | None, rate_card: RateCard
) -> list[dict[str, Any]]:
    """Score chaque option ``{format_id, daypart, channel}`` : 2 requêtes quel que soit le nombre
    d'options. Retourne ``[{"option": …, "scoring": …}]`` (snake_case ; camelisé à la sortie)."""
    options = list(options)

    # Ligne tarifaire retenue par clé composite (format, tranche, canal). Plusieurs lignes peuvent
    # partager la clé (supports ou durées différents) : on retient d'abord la ligne SANS support,
    # puis la durée la plus courte, puis l'id : le choix est déterministe.
    lines: dict[tuple, RateCardLine] = {}
    ordered = sorted(
        rate_card.lines.all(),
        key=lambda ln: (ln.support_id is not None, ln.duration_s or 0, str(ln.id)),
    )
    for line in ordered:
        lines.setdefault((line.format_id, line.daypart, line.channel), line)

    # Audience la plus récente par (format, tranche, canal) pour le segment demandé (M7)
    audiences: dict[tuple, Audience] = {}
    if target_segment:
        rows = (
            AudienceDataset.objects.filter(
                target_segment=target_segment,
                format_id__in={o["format_id"] for o in options},
            )
            .order_by("format_id", "daypart", "channel", "-period_end", "-imported_at", "id")
            .distinct("format_id", "daypart", "channel")
        )
        for row in rows:
            audiences[(row.format_id, row.daypart, row.channel)] = Audience(
                affinity_index=_float(row.affinity_index),
                reach_pct=_float(row.reach_pct),
                grp=_float(row.grp),
                period_end=row.period_end.isoformat(),
            )

    weights = active_weights()
    results = []
    for option in options:
        key = (option["format_id"], option["daypart"], option["channel"])
        line = lines.get(key)
        scoring = score_campaign_option(
            RateLine(float(line.gross_price), line.is_negotiable) if line else None,
            audiences.get(key),
            weights,
        )
        results.append(
            {
                "option": {
                    "format_id": str(option["format_id"]),
                    "daypart": option["daypart"],
                    "channel": option["channel"],
                },
                "scoring": scoring,
            }
        )
    return results


def is_degraded(results: list[dict[str, Any]]) -> bool:
    return any(item["scoring"]["mode"] != "COMPLET" for item in results)
