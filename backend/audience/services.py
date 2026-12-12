# backend/audience/services.py
from django.db import transaction
from django.db.models import Exists, OuterRef

from core.models import Setting
from pricing.models import RateCardLine

from .models import AudienceDataset


def segments_for_rate_card(rate_card_id) -> list[str]:
    """Segments d'audience disponibles pour au moins une ligne (format × tranche × canal) de la
    grille, tous formats confondus."""
    matching_line = RateCardLine.objects.filter(
        rate_card_id=rate_card_id,
        format_id=OuterRef("format_id"),
        daypart=OuterRef("daypart"),
        channel=OuterRef("channel"),
    )
    return list(
        AudienceDataset.objects.filter(Exists(matching_line))
        .order_by("target_segment")
        .values_list("target_segment", flat=True)
        .distinct()
    )


SEGMENTS_KEY = "target_segments"  # segments créés à la main (core.Setting)


def custom_segments() -> list[str]:
    row = Setting.objects.filter(pk=SEGMENTS_KEY).first()
    return [str(v) for v in row.value] if row and isinstance(row.value, list) else []


def segment_choices(rate_card_id) -> list[str]:
    """Choix des menus « Segment cible » / « Audience recherchée » : les segments créés à la main,
    plus ceux mesurés sur la grille. Une grille sans aucune mesure propose tous les segments
    connus plutôt qu'aucun."""
    known = AudienceDataset.objects.order_by("target_segment").values_list(
        "target_segment", flat=True
    )
    measured = segments_for_rate_card(rate_card_id) or list(known.distinct())
    return sorted(set(measured) | set(custom_segments()), key=str.casefold)


@transaction.atomic
def add_segment(name: str, *, user) -> tuple[str, bool]:
    """Ajoute un segment. Retourne ``(nom, créé)`` ; un nom déjà connu (casse ignorée) est repris."""
    Setting.objects.get_or_create(
        key=SEGMENTS_KEY, defaults={"value": [], "label": "Segments cibles"}
    )
    row = Setting.objects.select_for_update().get(pk=SEGMENTS_KEY)
    current = custom_segments()
    measured = AudienceDataset.objects.filter(target_segment__iexact=name).values_list(
        "target_segment", flat=True
    )
    existing = (
        next((v for v in current if v.casefold() == name.casefold()), None) or measured.first()
    )
    if existing:
        return existing, False
    row.value = [*current, name]
    row.updated_by = user
    row.save(update_fields=["value", "updated_by", "updated_at"])
    return name, True
