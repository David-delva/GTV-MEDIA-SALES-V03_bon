"""Règles de saisie communes aux formulaires (mêmes règles que ``frontend/src/utils/validation.ts``)."""

import re

from rest_framework import serializers

FULL_NAME_MIN = 8
PHONE_RE = re.compile(r"^\+241[0-9]{8}$")


def letters_only(value: str) -> str:
    """Champ « texte » (nom, ville, pays…) : les chiffres sont refusés."""
    if value and any(ch.isdigit() for ch in value):
        raise serializers.ValidationError("Les chiffres ne sont pas autorisés dans ce champ.")
    return value


def full_name(value: str) -> str:
    if not value:
        return value
    letters_only(value)
    if len(value.strip()) < FULL_NAME_MIN:
        raise serializers.ValidationError(
            f"Le nom complet doit comporter au moins {FULL_NAME_MIN} caractères."
        )
    return value


def gabon_phone(value: str) -> str:
    """Retourne le numéro sous la forme ``+241XXXXXXXX`` (séparateurs retirés)."""
    if not value or not value.strip():
        return value
    compact = re.sub(r"[\s.\-]", "", value)
    if not PHONE_RE.match(compact):
        raise serializers.ValidationError("Numéro invalide : +241 suivi de 8 chiffres.")
    return compact
