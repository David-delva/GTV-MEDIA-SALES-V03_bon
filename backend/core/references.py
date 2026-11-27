# backend/core/references.py
"""Références métier séquentielles : ``PRJ-AAAA-NNNN`` (projets), ``DEM-AAAA-NNNN`` (demandes).

Sans collision en concurrence (K3) : un verrou consultatif PostgreSQL, propre à
``préfixe-année``, sérialise les créations jusqu'à la fin de la transaction de l'appelant.
Le verrou n'a de sens que si l'INSERT se fait dans la MÊME transaction : l'appelant doit donc
entourer ``next_reference()`` + ``create()`` d'un ``transaction.atomic()``. La contrainte
``unique`` du champ reste le filet de sécurité final.
"""

import re

from django.db import connection
from django.db.models import IntegerField, Max
from django.db.models.functions import Cast, Substr
from django.utils import timezone


def next_reference(model, prefix: str, *, field: str = "reference", year: int | None = None) -> str:
    if not connection.in_atomic_block:
        raise RuntimeError("next_reference() doit être appelé dans un transaction.atomic().")
    year = year or timezone.localdate().year  # année civile du fuseau du projet (Libreville)
    stem = f"{prefix}-{year}-"
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", [stem])
    last = (
        model.objects.filter(**{f"{field}__regex": rf"^{re.escape(stem)}[0-9]+$"}).aggregate(
            n=Max(Cast(Substr(field, len(stem) + 1), IntegerField()))
        )["n"]
        or 0
    )
    return f"{stem}{last + 1:04d}"
