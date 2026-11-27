# backend/audience/services.py
from django.db.models import Exists, OuterRef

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
