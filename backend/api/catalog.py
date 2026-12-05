"""Catalogue publicitaire de la grille par défaut : site public et espace client."""

from django.db.models import F

from audience.services import segment_choices
from catalog.images import image_path
from core.errors import AppError
from pricing.services import get_default_rate_card
from quotes.booking import limited_slots


def catalog_payload() -> dict:
    try:
        card = get_default_rate_card()
    except AppError:  # pas de grille : le site public l'affiche, ce n'est pas une erreur
        return {"rate_card": None, "lines": [], "segments": [], "limited_slots": []}
    lines = (
        card.lines.filter(format__is_active=True)
        .select_related("format")
        .annotate(image_digest=F("format__image__digest"))
        .order_by("format__category", "format__duration_sec", "format__code", "daypart", "channel")
    )
    # NB : ``discount_max_pct`` (remise maximale négociable) n'est volontairement PAS exposé
    # au public : c'est une donnée commerciale interne.
    return {
        "rate_card": {"id": card.id, "name": card.name, "valid_from": card.valid_from},
        "lines": [
            {
                "format_id": ln.format_id,
                "format_label": ln.format.label,
                "category": ln.format.category,
                "duration_sec": ln.format.duration_sec,
                "image_url": image_path(ln.format_id, ln.image_digest),
                "daypart": ln.daypart,
                "channel": ln.channel,
                "gross_price": ln.gross_price,
                "currency": ln.currency,
            }
            for ln in lines
        ],
        "segments": segment_choices(card.id),
        "limited_slots": limited_slots(),
    }
