"""Lecture typée des paramètres ``core.Setting`` (TVA, délais, coordonnées de GTV…)."""

from decimal import Decimal, InvalidOperation
from typing import Any

from .models import Setting

_HUNDRED = Decimal(100)

DEFAULT_COMPANY_NAME = "Gabon Télévisions — GTV Media Sales"
COMPANY_INFO_KEYS = (
    "name",
    "address",
    "city",
    "country",
    "tax_id",
    "rccm",
    "phone",
    "email",
    "bank_details",
)


def get_setting(key: str, default: Any = None) -> Any:
    row = Setting.objects.filter(pk=key).first()
    return default if row is None else row.value


def tva_rate() -> Decimal:
    """Taux de TVA (%) ; 0 si absent ou invalide."""
    try:
        rate = Decimal(str(get_setting("tva_rate", 0)))
    except InvalidOperation, TypeError, ValueError:
        return Decimal(0)
    return rate if Decimal(0) <= rate <= _HUNDRED else Decimal(0)


def int_setting(key: str, default: int, *, minimum: int = 0, maximum: int = 3650) -> int:
    try:
        value = int(get_setting(key, default))
    except TypeError, ValueError:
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


BILLING_REQUIRED_FIELD_LABELS = {
    "address": "adresse",
    "city": "ville",
    "legal_name": "raison sociale",
    "tax_id": "NIF",
    "rccm": "RCCM",
    "email": "e-mail",
    "phone": "téléphone",
}


def required_billing_fields() -> list[str]:
    value = get_setting("required_billing_fields", ["address", "city"])
    if not isinstance(value, list):
        return ["address", "city"]
    fields = [f for f in value if isinstance(f, str) and f in BILLING_REQUIRED_FIELD_LABELS]
    return fields or ["address", "city"]


def free_line_discount_max_pct() -> Decimal:
    try:
        rate = Decimal(str(get_setting("free_line_discount_max_pct", 0)))
    except InvalidOperation, TypeError, ValueError:
        return Decimal(0)
    return rate if Decimal(0) <= rate <= _HUNDRED else Decimal(0)


def cpm_ref() -> Decimal | None:
    raw = get_setting("cpm_ref", None)
    if raw in (None, ""):
        return None
    try:
        value = Decimal(str(raw))
    except InvalidOperation, TypeError, ValueError:
        return None
    return value if value > 0 else None


def forbidden_sector(sector_code: str | None) -> bool:
    forbidden = get_setting("forbidden_sectors", [])
    if not sector_code or not isinstance(forbidden, list):
        return False
    return sector_code.strip().casefold() in {str(s).strip().casefold() for s in forbidden}
