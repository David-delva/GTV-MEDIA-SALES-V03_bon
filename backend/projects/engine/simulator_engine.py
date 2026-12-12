# backend/projects/engine/simulator_engine.py
"""Moteur du simulateur budgétaire — port FIDÈLE de ``simulatorEngine.ts``.

Algorithme : rééquilibrage proportionnel avec verrous. Toutes les fonctions sont pures et
déterministes, donc testables à 100 %.

Décision Q3 (M4) : le simulateur INTERACTIF reste côté frontend (``frontend/src/engine/
simulatorEngine.ts``, utilisé par ``simulatorStore``). Ce port Python sert de RÉFÉRENCE SERVEUR :
revalider un plan média à la soumission d'un projet ou d'une demande de devis sans faire
confiance aux totaux envoyés par le navigateur. Les deux implémentations doivent rester
alignées : les tests ``test_simulator_engine.py`` reprennent ceux de Jest.

Les montants sont des ``Decimal`` (tâche M5) ; les quantités sont des passages ENTIERS.
``Math.round`` (la moitié monte) est reproduit par ``core.numeric.js_round_decimal``.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any, Literal

from core.numeric import (
    Number,
    fmt_number,
    fr_number,
    is_finite,
    js_round_decimal,
    round_half_up,
    to_decimal,
)

WarningType = Literal["OVER_BUDGET", "UNDER_BUDGET", "ALL_LOCKED", "DISCOUNT_EXCEEDED", "NO_LINES"]

# Tolérance pour considérer le budget comme équilibré (en FCFA)
BALANCE_TOLERANCE = Decimal(1)

_HUNDRED = Decimal(100)
_ZERO = Decimal(0)


# ── Types ────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class SimulatorLine:
    """Une ligne du plan média dans le simulateur."""

    id: str
    format_id: str
    format_label: str  # ex. « Spot 30s »
    daypart: str
    channel: str
    gross_price_unit: Decimal  # prix unitaire brut (depuis la ligne tarifaire)
    quantity: int  # nombre de passages
    discount_pct: Decimal  # remise négociée (0 à discount_max_pct)
    discount_max_pct: Decimal  # plafond de remise autorisé
    is_locked: bool = False  # verrou : la ligne ne participe pas au rééquilibrage
    scoring: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        for name in ("gross_price_unit", "discount_pct", "discount_max_pct"):
            object.__setattr__(self, name, to_decimal(getattr(self, name)))


@dataclass(frozen=True)
class SimulatorWarning:
    type: WarningType
    message: str
    line_id: str | None = None


@dataclass
class SimulatorComputed:
    """Valeurs calculées — recalculées à chaque mutation, jamais stockées."""

    total_gross: Decimal  # Σ (prix unitaire × quantité)
    total_net: Decimal  # Σ (prix unitaire × quantité × (1 − remise/100))
    total_budget_allocated: Decimal  # = total_net (alias sémantique)
    budget_remaining: Decimal  # budget cible − total_net
    budget_usage_pct: Decimal  # total_net / budget cible × 100
    is_balanced: bool  # |budget_remaining| ≤ tolérance
    can_rebalance: bool  # au moins une ligne libre existe
    warnings: list[SimulatorWarning] = field(default_factory=list)


# ── Calculs dérivés ──────────────────────────────────────────────────────────
def line_net_price(line: SimulatorLine) -> Decimal:
    """Prix net d'une ligne après remise."""
    return line.gross_price_unit * line.quantity * (1 - line.discount_pct / _HUNDRED)


def line_gross_price(line: SimulatorLine) -> Decimal:
    """Prix brut d'une ligne, sans remise."""
    return line.gross_price_unit * line.quantity


def compute_simulator(lines: Sequence[SimulatorLine], budget_target: Number) -> SimulatorComputed:
    """Toutes les valeurs dérivées de l'état (source unique de vérité = les lignes)."""
    budget_target = to_decimal(budget_target)
    warnings: list[SimulatorWarning] = []

    if len(lines) == 0:
        warnings.append(SimulatorWarning("NO_LINES", "Aucune ligne dans le plan média."))

    total_gross = sum((line_gross_price(line) for line in lines), _ZERO)
    total_net = sum((line_net_price(line) for line in lines), _ZERO)
    budget_remaining = budget_target - total_net
    budget_usage_pct = (total_net / budget_target) * _HUNDRED if budget_target > 0 else _ZERO
    is_balanced = abs(budget_remaining) <= BALANCE_TOLERANCE
    can_rebalance = any(not line.is_locked for line in lines)

    # Avertissements
    if total_net > budget_target + BALANCE_TOLERANCE:
        warnings.append(
            SimulatorWarning(
                "OVER_BUDGET", f"Dépassement de {_fmt(total_net - budget_target)} FCFA."
            )
        )
    if budget_target > 0 and total_net < budget_target * Decimal("0.8"):
        usage = round_half_up(budget_usage_pct, "0.1")
        warnings.append(SimulatorWarning("UNDER_BUDGET", f"Budget sous-utilisé à {usage}%."))
    if len(lines) > 0 and not can_rebalance:
        warnings.append(
            SimulatorWarning(
                "ALL_LOCKED", "Toutes les lignes sont verrouillées. Rééquilibrage impossible."
            )
        )

    return SimulatorComputed(
        total_gross=total_gross,
        total_net=total_net,
        total_budget_allocated=total_net,
        budget_remaining=budget_remaining,
        budget_usage_pct=budget_usage_pct,
        is_balanced=is_balanced,
        can_rebalance=can_rebalance,
        warnings=warnings,
    )


# ── Rééquilibrage proportionnel ──────────────────────────────────────────────
def _effective_unit_price(line: SimulatorLine) -> Decimal:
    return line.gross_price_unit * (1 - line.discount_pct / _HUNDRED)


def _quantity_for(net: Decimal, unit_price: Decimal, fallback: int) -> int:
    """Passages entiers pour atteindre ``net`` : ``max(0, round(net / prix))``."""
    if unit_price <= 0:
        return fallback
    return max(0, js_round_decimal(net / unit_price))


def rebalance_lines(
    lines: Sequence[SimulatorLine],
    changed_line_id: str,
    new_net_budget: Number,  # budget net souhaité pour la ligne modifiée
    budget_target: Number,
) -> list[SimulatorLine] | None:
    """Rééquilibre les lignes libres après modification d'une ligne cible.

    Invariant maintenu : Σ ``line_net_price`` = ``budget_target`` (à la tolérance près).

    Stratégie : chaque ligne libre absorbe une fraction du delta proportionnelle à son poids
    budgétaire actuel parmi les lignes libres. La dernière ligne libre absorbe le résidu des
    quantités arrondies. Retourne ``None`` si le rééquilibrage est impossible (aucune ligne
    libre, passages entiers inatteignables, budget insuffisant…).
    """
    if not is_finite(new_net_budget):
        return None
    new_net_budget = to_decimal(new_net_budget)
    budget_target = to_decimal(budget_target)

    changed_line = next((line for line in lines if line.id == changed_line_id), None)
    if changed_line is None or changed_line.is_locked or new_net_budget < 0:
        return None

    free_lines = [line for line in lines if line.id != changed_line_id and not line.is_locked]

    # Bloquant : impossible de rééquilibrer sans lignes libres
    if len(free_lines) == 0:
        return None

    current_net_changed = line_net_price(changed_line)
    effective_unit_price_changed = _effective_unit_price(changed_line)
    if (
        effective_unit_price_changed <= 0
        and abs(new_net_budget - current_net_changed) > BALANCE_TOLERANCE
    ):
        return None

    # Les quantités sont des passages entiers : on redistribue le delta réellement atteignable.
    updated_changed_line = replace(
        changed_line,
        quantity=_quantity_for(new_net_budget, effective_unit_price_changed, changed_line.quantity),
    )
    actual_new_net_changed = line_net_price(updated_changed_line)
    delta = actual_new_net_changed - current_net_changed  # positif = la ligne augmente

    sum_free_net = sum((line_net_price(line) for line in free_lines), _ZERO)

    # Impossible si les lignes libres n'ont pas assez de budget à absorber (pas sous 0)
    if sum_free_net - delta < 0:
        return None

    # Redistribution proportionnelle
    residual = delta
    updated_free: list[SimulatorLine] = []
    for idx, line in enumerate(free_lines):
        is_last = idx == len(free_lines) - 1
        current_net = line_net_price(line)

        # Poids de cette ligne parmi les lignes libres
        weight = current_net / sum_free_net if sum_free_net > 0 else Decimal(1) / len(free_lines)

        # Nouveau budget net : la dernière ligne absorbe le résidu d'arrondi
        new_net = current_net - residual if is_last else current_net - delta * weight
        residual -= delta * weight

        # qty = net / (prix unitaire × (1 − remise/100))
        updated_free.append(
            replace(
                line, quantity=_quantity_for(new_net, _effective_unit_price(line), line.quantity)
            )
        )

    # Reconstruction : la dernière ligne libre absorbe le résidu des quantités réellement arrondies
    free_ids = {line.id for line in free_lines}
    updated_free_map = {line.id: line for line in updated_free}
    last_free_line = free_lines[-1]

    total_without_last_line = _ZERO
    for line in lines:
        if line.id == last_free_line.id:
            continue
        if line.id == changed_line_id:
            total_without_last_line += line_net_price(updated_changed_line)
        elif line.id in free_ids:
            total_without_last_line += line_net_price(updated_free_map[line.id])
        else:
            total_without_last_line += line_net_price(line)

    target_last_net = budget_target - total_without_last_line
    if target_last_net < -BALANCE_TOLERANCE:
        return None

    last_updated = updated_free_map[last_free_line.id]
    corrected_last_line = replace(
        last_updated,
        quantity=_quantity_for(
            max(_ZERO, target_last_net), _effective_unit_price(last_updated), last_updated.quantity
        ),
    )

    result: list[SimulatorLine] = []
    for line in lines:
        if line.id == changed_line_id:
            result.append(updated_changed_line)
        elif line.id == last_free_line.id:
            result.append(corrected_last_line)
        elif line.id in free_ids:
            result.append(updated_free_map[line.id])
        else:
            result.append(line)  # lignes verrouillées : inchangées

    total_net = sum((line_net_price(line) for line in result), _ZERO)
    return result if abs(total_net - budget_target) <= BALANCE_TOLERANCE else None


# ── Validations métier ───────────────────────────────────────────────────────
def validate_discount(line: SimulatorLine, new_discount_pct: Number) -> SimulatorWarning | None:
    """Vérifie qu'une remise ne dépasse pas le plafond autorisé."""
    new_discount_pct = to_decimal(new_discount_pct)
    if new_discount_pct > line.discount_max_pct:
        return SimulatorWarning(
            type="DISCOUNT_EXCEEDED",
            line_id=line.id,
            message=(
                f"Remise {fmt_number(new_discount_pct)}% dépasse le plafond autorisé de "
                f'{fmt_number(line.discount_max_pct)}% pour "{line.format_label}".'
            ),
        )
    return None


def _fmt(value: Decimal) -> str:
    """Affichage interne : ``Intl.NumberFormat('fr-FR')`` après ``Math.round``."""
    return fr_number(js_round_decimal(value))
