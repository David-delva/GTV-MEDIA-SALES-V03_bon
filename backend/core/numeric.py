# backend/core/numeric.py
"""Utilitaires numériques des moteurs métier (ports de scoring / simulation).

Trois besoins, tous liés à la fidélité avec les moteurs TypeScript d'origine :

* **Montants en** ``Decimal`` (tâche M5) : jamais de ``float`` pour de l'argent. ``to_decimal``
  convertit sans bruit binaire (``Decimal(0.1)`` donnerait ``0.1000000000000000055…``).
* **Arrondi à la JavaScript** : ``Math.round`` arrondit la moitié vers +∞ (``round(2.5) == 3``,
  ``round(-2.5) == -2``), alors que ``round()`` de Python fait l'arrondi bancaire
  (``round(2.5) == 2``). ``js_round`` / ``js_round_decimal`` reproduisent ``Math.round``.
* **Affichage à la JavaScript** : ``125`` et non ``125.0`` dans les libellés, et l'espace fine
  insécable (U+202F) de ``Intl.NumberFormat('fr-FR')`` comme séparateur de milliers.
"""

import math
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal, InvalidOperation

Number = int | float | Decimal

NARROW_NBSP = "\u202f"  # séparateur de milliers de 'fr-FR' (ICU), pas l'espace ordinaire


def to_decimal(value: Number | str | None) -> Decimal | None:
    """Convertit en ``Decimal`` sans bruit binaire. ``None`` reste ``None``.

    Un ``float`` passe par sa représentation décimale la plus courte (``repr``), comme le ferait
    JavaScript en affichant le nombre. Lève ``TypeError`` pour un type non numérique.
    """
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        raise TypeError("Un booléen n'est pas un nombre.")
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(repr(value))
    if isinstance(value, str):
        try:
            return Decimal(value.strip())
        except InvalidOperation as exc:
            raise ValueError(f"Nombre invalide : {value!r}") from exc
    raise TypeError(f"Type non numérique : {type(value).__name__}")


def is_finite(value: Number | None) -> bool:
    """Équivalent de ``Number.isFinite`` (``None``, ``NaN`` et ±∞ donnent ``False``)."""
    if value is None:
        return False
    if isinstance(value, Decimal):
        return value.is_finite()
    return math.isfinite(value)


def js_round(value: float, decimals: int = 0) -> float:
    """``Math.round(value * 10**d) / 10**d`` : la moitié monte (vers +∞)."""
    factor = 10**decimals
    return math.floor(value * factor + 0.5) / factor


def js_round_decimal(value: Decimal) -> int:
    """``Math.round`` sur un ``Decimal`` exact : entier le plus proche, la moitié vers +∞."""
    return int((value + Decimal("0.5")).to_integral_value(rounding=ROUND_FLOOR))


def round_half_up(value: Decimal, places: str = "0.01") -> Decimal:
    """Arrondi commercial (la moitié s'éloigne de zéro) à ``places`` (ex. ``"0.1"``)."""
    return value.quantize(Decimal(places), rounding=ROUND_HALF_UP)


def fmt_number(value: Number) -> str:
    """Affichage d'un nombre comme ``String(n)`` en JavaScript : ``125`` (pas ``125.0``)."""
    if isinstance(value, Decimal):
        text = format(value.normalize(), "f")
        return text
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def fr_number(value: Number, max_fraction_digits: int = 0) -> str:
    """Équivalent de ``new Intl.NumberFormat('fr-FR', {maximumFractionDigits})`` : ``5 000 000``.

    Séparateur de milliers : espace fine insécable U+202F ; décimales : virgule.
    """
    dec = to_decimal(value)
    quantum = Decimal(1).scaleb(-max_fraction_digits)
    rounded = dec.quantize(quantum, rounding=ROUND_HALF_UP)
    sign = "-" if rounded < 0 else ""
    integer_part, _, fraction = format(abs(rounded).normalize(), "f").partition(".")
    grouped = f"{int(integer_part):,}".replace(",", NARROW_NBSP)
    return f"{sign}{grouped}" + (f",{fraction}" if fraction else "")
