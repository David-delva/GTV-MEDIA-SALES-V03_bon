"""Lecture typée des paramètres ``core.Setting`` (TVA, délais, coordonnées de GTV…)."""

from decimal import Decimal, InvalidOperation
from typing import Any

from .models import Setting

_HUNDRED = Decimal(100)

DEFAULT_COMPANY_NAME = "Gabon Télévisions — GTV Media Sales"
COMPANY_INFO_KEYS = ("name", "address", "city", "country", "tax_id", "rccm", "phone", "email", "bank_details")


def get_setting(key: str, default: Any = None) -> Any:
    row = Setting.objects.filter(pk=key).first()
    return default if row is None else row.value


def tva_rate() -> Decimal:
    """Taux de TVA (%) ; 0 si absent ou invalide."""
    try:
        rate = Decimal(str(get_setting("tva_rate", 0)))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(0)
    return rate if Decimal(0) <= rate <= _HUNDRED else Decimal(0)


def int_setting(key: str, default: int, *, minimum: int = 0, maximum: int = 3650) -> int:
    try:
        value = int(get_setting(key, default))
    except (TypeError, ValueError):
        return default
    return value if minimum <= value <= maximum else default


def payment_terms_days() -> int:
    return int_setting("payment_terms_days", 30)


def quote_validity_days() -> int:
    return int_setting("quote_validity_days", 30, minimum=1)


def company_info() -> dict[str, str]:
    raw = get_setting("company_info", {}) or {}
    raw = raw if isinstance(raw, dict) else {}
    info = {key: str(raw.get(key) or "") for key in COMPANY_INFO_KEYS}
    info["name"] = info["name"] or DEFAULT_COMPANY_NAME
    return info


def text_setting(key: str, default: str = "") -> str:
    value = get_setting(key, default)
    return value if isinstance(value, str) else default


def currency() -> str:
    value = get_setting("currency", "FCFA")
    return value if isinstance(value, str) and len(value) in (3, 4) else "FCFA"
