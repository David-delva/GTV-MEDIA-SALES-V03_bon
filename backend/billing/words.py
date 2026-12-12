"""Montant en toutes lettres, en français (reçus et factures).

Orthographe traditionnelle : « vingt et un », « quatre-vingts », « deux cents »,
« deux cent mille », « quatre-vingts millions ». Pluriel de « cent » et « quatre-vingt » quand
le nombre se termine par eux ou qu'ils précèdent « million(s) » / « milliard(s) » (des noms),
mais pas devant « mille » (adjectif numéral invariable).
"""

from decimal import ROUND_HALF_UP, Decimal

_UNITS = [
    "zéro",
    "un",
    "deux",
    "trois",
    "quatre",
    "cinq",
    "six",
    "sept",
    "huit",
    "neuf",
    "dix",
    "onze",
    "douze",
    "treize",
    "quatorze",
    "quinze",
    "seize",
]
_TENS = {2: "vingt", 3: "trente", 4: "quarante", 5: "cinquante", 6: "soixante"}

CURRENCY_NAMES = {
    "FCFA": ("franc CFA", "francs CFA"),
    "EUR": ("euro", "euros"),
    "USD": ("dollar", "dollars"),
}


def _below_100(n: int) -> str:
    if n <= 16:
        return _UNITS[n]
    if n < 20:
        return "dix-" + _UNITS[n - 10]
    tens, unit = divmod(n, 10)
    if tens in (7, 9):  # soixante-dix…, quatre-vingt-dix…
        base = "soixante" if tens == 7 else "quatre-vingt"
        rest = n - (60 if tens == 7 else 80)
        if tens == 7 and rest == 11:
            return "soixante et onze"
        return f"{base}-{_below_100(rest)}"
    if tens == 8:
        return "quatre-vingts" if unit == 0 else f"quatre-vingt-{_UNITS[unit]}"
    word = _TENS[tens]
    if unit == 0:
        return word
    if unit == 1:
        return f"{word} et un"
    return f"{word}-{_UNITS[unit]}"


def _below_1000(n: int, *, plural_ok: bool) -> str:
    """``plural_ok`` : False quand le groupe est suivi de « mille » (cent/vingt invariables)."""
    hundreds, rest = divmod(n, 100)
    parts = []
    if hundreds:
        if hundreds == 1:
            parts.append("cent")
        else:
            parts.append(f"{_UNITS[hundreds]} cent" + ("s" if rest == 0 and plural_ok else ""))
    if rest:
        word = _below_100(rest)
        if not plural_ok and word.endswith("quatre-vingts"):
            word = word[:-1]
        parts.append(word)
    return " ".join(parts)


def number_to_words(n: int) -> str:
    if n < 0:
        return "moins " + number_to_words(-n)
    if n == 0:
        return "zéro"
    parts = []
    for value, singular, plural in (
        (10**9, "milliard", "milliards"),
        (10**6, "million", "millions"),
    ):
        count, n = divmod(n, value)
        if count:
            parts.append(f"{number_to_words(count)} {singular if count == 1 else plural}")
    thousands, n = divmod(n, 1000)
    if thousands:
        parts.append(
            "mille" if thousands == 1 else f"{_below_1000(thousands, plural_ok=False)} mille"
        )
    if n:
        parts.append(_below_1000(n, plural_ok=True))
    return " ".join(parts)


def amount_to_words(amount: Decimal, currency: str = "FCFA") -> str:
    """``125000.50`` -> « cent vingt-cinq mille francs CFA et cinquante centimes »."""
    amount = Decimal(amount).quantize(Decimal("0.01"), ROUND_HALF_UP)
    negative = amount < 0
    amount = abs(amount)
    whole = int(amount)
    cents = int((amount - whole) * 100)
    singular, plural = CURRENCY_NAMES.get(currency, (currency, currency))
    words = number_to_words(whole)
    # « un million de francs » : « de » après million(s)/milliard(s) en fin de nombre
    joiner = " de " if words.endswith(("million", "millions", "milliard", "milliards")) else " "
    text = f"{words}{joiner}{singular if whole <= 1 else plural}"
    if cents:
        text += f" et {number_to_words(cents)} centime{'s' if cents > 1 else ''}"
    text = ("moins " if negative else "") + text
    return text[0].upper() + text[1:]
