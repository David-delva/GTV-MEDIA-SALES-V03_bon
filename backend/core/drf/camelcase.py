# backend/core/drf/camelcase.py
"""Conversion snake_case <-> camelCase des CLÉS JSON (tâche H4).

Le frontend parle camelCase (``formatId``, ``durationSec``), Python parle snake_case.
Seules les clés sont converties, jamais les valeurs. Sont laissées intactes les clés qui ne
ressemblent pas à un identifiant ``minuscule-d'abord`` : ``PRIME``, ``NOTORIETE``, UUID
commençant par un chiffre, etc. (clés de dictionnaires métier stockés en JSON).

Limite connue : pas d'acronymes dans les clés (``formatID`` ne fait pas l'aller-retour).
"""

import re
from collections.abc import Mapping
from typing import Any

_SNAKE_KEY = re.compile(r"^[a-z][a-z0-9_]*$")
_CAMEL_KEY = re.compile(r"^[a-z][A-Za-z0-9_]*$")
_UNDERSCORE_LETTER = re.compile(r"_([a-z])")
_UPPER_AFTER_ALNUM = re.compile(r"(?<=[a-z0-9])([A-Z])")


def to_camel(key: Any) -> Any:
    if isinstance(key, str) and _SNAKE_KEY.match(key):
        return _UNDERSCORE_LETTER.sub(lambda m: m.group(1).upper(), key)
    return key


def to_snake(key: Any) -> Any:
    if isinstance(key, str) and _CAMEL_KEY.match(key):
        return _UPPER_AFTER_ALNUM.sub(lambda m: "_" + m.group(1).lower(), key)
    return key


def _walk(value: Any, convert) -> Any:
    if isinstance(value, Mapping):
        return {convert(k): _walk(v, convert) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_walk(v, convert) for v in value]
    return value


def camelize(data: Any) -> Any:
    """snake_case -> camelCase (sortie API)."""
    return _walk(data, to_camel)


def underscoreize(data: Any) -> Any:
    """camelCase -> snake_case (entrée API)."""
    return _walk(data, to_snake)
