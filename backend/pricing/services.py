# backend/pricing/services.py
"""Règles métier des grilles tarifaires (partie J) : grille par défaut, activation, duplication."""

import uuid

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone

from core.audit import write_audit
from core.errors import AppError

from .models import Coefficient, DiscountRule, RateCard, RateCardLine


def get_default_rate_card() -> RateCard:
    """Grille ACTIVE marquée par défaut (SQL 009 : plusieurs grilles ACTIVE possibles, une seule
    par défaut) et non expirée. 404 ``NO_ACTIVE_RATE_CARD`` si aucune n'est disponible."""
    today = timezone.localdate()
    card = (
        RateCard.objects.filter(is_default=True, status=RateCard.Status.ACTIVE)
        .filter(Q(valid_to__isnull=True) | Q(valid_to__gte=today))
        .first()
    )
    if card is None:
        raise AppError(404, "NO_ACTIVE_RATE_CARD", "Aucune grille tarifaire active")
    return card


def ensure_draft(card: RateCard) -> None:
    if card.status != RateCard.Status.DRAFT:
        raise AppError(
            409,
            "RATE_CARD_NOT_DRAFT",
            "Seule une grille en brouillon peut être modifiée.",
        )


def activate_rate_card(card_id: uuid.UUID, *, user, request) -> RateCard:
    """J6 — passe un brouillon en ACTIVE et en fait la grille par défaut.

    Tout se joue dans UNE transaction, avec verrou sur les grilles concernées : l'ancienne
    grille par défaut est archivée AVANT que la nouvelle ne le devienne (index unique partiel
    ``uq_rate_card_single_default``). Les autres grilles ACTIVE non par défaut sont conservées.
    """
    with transaction.atomic():
        card = get_object_or_404(RateCard.objects.select_for_update(), pk=card_id)
        ensure_draft(card)
        if card.valid_to is not None and card.valid_to < timezone.localdate():
            raise AppError(
                409,
                "RATE_CARD_EXPIRED",
                "Impossible d'activer une grille dont la date de fin est dépassée.",
            )
        if not card.lines.exists():
            raise AppError(
                409,
                "RATE_CARD_EMPTY",
                "Ajoutez au moins une ligne tarifaire avant d'activer la grille.",
            )

        previous = list(
            RateCard.objects.select_for_update().filter(is_default=True).exclude(pk=card.pk)
        )
        for old in previous:
            old.is_default = False
            old.status = RateCard.Status.ARCHIVED
            old.save(update_fields=["is_default", "status"])

        card.status = RateCard.Status.ACTIVE
        card.is_default = True
        card.save(update_fields=["status", "is_default"])

        write_audit(
            "RATE_CARD_ACTIVATED",
            entity="rate_card",
            entity_id=card.id,
            user=user,
            request=request,
            before={"status": RateCard.Status.DRAFT, "is_default": False},
            after={
                "status": card.status,
                "is_default": True,
                "archived_rate_card_ids": [str(old.id) for old in previous],
            },
        )
    return card


def _copy_rows(model, rows, rate_card: RateCard) -> None:
    """Recopie des lignes rattachées à une grille (toutes les colonnes sauf l'id et la grille)."""
    fields = [f.name for f in model._meta.concrete_fields if f.name not in ("id", "rate_card")]
    model.objects.bulk_create(
        model(rate_card=rate_card, **{name: getattr(row, name) for name in fields}) for row in rows
    )


def duplicate_rate_card(card_id: uuid.UUID, *, user, request) -> RateCard:
    """Crée un BROUILLON identique à une grille (publiée ou non) pour en préparer une nouvelle version.

    Les grilles publiées restant immuables, c'est la façon de « modifier » des tarifs : on duplique,
    on ajuste le brouillon, puis on l'active (l'ancienne grille est alors archivée).
    """
    with transaction.atomic():
        source = get_object_or_404(RateCard, pk=card_id)
        today = timezone.localdate()
        copy = RateCard.objects.create(
            name=f"{source.name} (copie)"[:150],
            valid_from=today,
            valid_to=source.valid_to if source.valid_to and source.valid_to > today else None,
            status=RateCard.Status.DRAFT,
            created_by=user,
        )
        _copy_rows(RateCardLine, source.lines.all(), copy)
        _copy_rows(DiscountRule, source.discount_rules.all(), copy)
        _copy_rows(Coefficient, source.coefficients.all(), copy)
        write_audit(
            "RATE_CARD_DUPLICATED",
            entity="rate_card",
            entity_id=copy.id,
            user=user,
            request=request,
            after={"name": copy.name, "source_id": str(source.id), "lines": copy.lines.count()},
        )
    return copy
