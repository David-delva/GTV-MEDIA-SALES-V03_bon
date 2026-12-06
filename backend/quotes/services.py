# backend/quotes/services.py
"""Demandes de devis visiteurs (partie L) : création, jeton de suivi, consultation.

Jeton de suivi (RG-08) : 256 bits aléatoires (``secrets.token_urlsafe(32)``), seul son hachage
SHA-256 est stocké ; il n'apparaît en clair que dans la réponse de création et dans l'e-mail
d'accusé de réception.
"""

import hashlib
import logging
import secrets
from datetime import timedelta
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from core.errors import AppError
from core.models import Setting
from core.references import next_reference
from crm.models import Advertiser, Contact
from pricing.models import RateCard, RateCardLine

from . import booking, notifications
from .models import QuoteRequest, TrackingToken

SUBJECT = "quote_request"
MAX_TOKEN_LENGTH = 200


def get_setting(key: str, default: Any = None) -> Any:
    row = Setting.objects.filter(pk=key).first()
    return default if row is None else row.value


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def token_ttl_days() -> int:
    value = get_setting("tracking_token_ttl_days", settings.TRACKING_TOKEN_TTL_DAYS)
    return value if isinstance(value, int) and value > 0 else settings.TRACKING_TOKEN_TTL_DAYS


def forbidden_sector(sector_code: str | None) -> bool:
    forbidden = get_setting("forbidden_sectors", [])
    if not sector_code or not isinstance(forbidden, list):
        return False
    return sector_code.strip().casefold() in {str(s).strip().casefold() for s in forbidden}


def _money(value: Decimal | str | None):
    return None if value is None else Decimal(str(value))


def build_plan(rate_card: RateCard, selections: list[dict]) -> list[dict]:
    """Prix et libellés lus dans la GRILLE, jamais fournis par le client. Une sélection qui ne
    correspond à aucune ligne de la grille est refusée."""
    lines: dict[tuple, RateCardLine] = {}
    ordered = sorted(
        rate_card.lines.select_related("format"),
        key=lambda ln: (ln.support_id is not None, ln.duration_s or 0, str(ln.id)),
    )
    for line in ordered:
        if line.format.is_active:
            lines.setdefault((line.format_id, line.daypart, line.channel), line)

    plan = []
    for sel in selections:
        line = lines.get((sel["format_id"], sel["daypart"], sel["channel"]))
        if line is None:
            raise AppError(
                400, "INVALID_SELECTION",
                "Une option choisie ne figure pas dans la grille tarifaire en vigueur.",
            )
        plan.append({
            "format_id": str(line.format_id),
            "format_label": line.format.label,
            "daypart": line.daypart,
            "channel": line.channel,
            "quantity": sel["quantity"],
            "gross_price_unit": str(line.gross_price),
            "gross_total": str(line.gross_price * sel["quantity"]),
            "currency": line.currency,
        })
    return plan


def present_plan(snapshot: dict | None) -> list[dict]:
    """Plan stocké (montants en chaînes, exacts) -> montants numériques pour l'API."""
    plan = (snapshot or {}).get("plan", [])
    return [
        {**item, "gross_price_unit": _money(item["gross_price_unit"]), "gross_total": _money(item["gross_total"])}
        for item in plan
    ]


def present_brief(brief: dict | None) -> dict | None:
    if brief is None:
        return None
    brief = dict(brief)
    # Clé de SORTIE déjà en camelCase : le rendu ne convertit que les clés 100 % minuscules,
    # une clé contenant une majuscule (« budgetHT ») traverse donc telle quelle.
    brief["budgetHT"] = _money(brief.pop("budget_ht", None))
    return brief


@transaction.atomic
def create_visitor_request(data: dict, client=None) -> tuple[QuoteRequest, str]:
    """L3 — crée Advertiser + Contact + QuoteRequest (sans projet) + jeton. Retourne
    ``(demande, jeton_en_clair)``.
    ``client`` : demande faite depuis l'espace client, rattachée à cette fiche (pas de nouvel accès)."""
    brief, contact_data = data["brief"], data["contact"]
    if forbidden_sector(brief.get("sector_code")):
        raise AppError(400, "FORBIDDEN_SECTOR", "Ce secteur d'activité n'est pas accepté.")

    rate_card, plan = None, []
    if data.get("rate_card_id"):
        rate_card = RateCard.objects.filter(pk=data["rate_card_id"], status=RateCard.Status.ACTIVE).first()
        if rate_card is None:
            raise AppError(400, "INVALID_RATE_CARD", "La grille tarifaire choisie n'est plus disponible.")
        plan = build_plan(rate_card, data["selections"])
        formats = {str(line.format_id): line.format
                   for line in rate_card.lines.select_related("format")}
        chosen = booking.check_request(
            [{**sel, "format_label": item["format_label"], "format": formats[item["format_id"]]}
             for sel, item in zip(data["selections"], plan, strict=True)],
            brief.get("period_start"), brief.get("period_end"),
        )
        for index, row in chosen.items():
            plan[index].update(ad_break_id=str(row.id), air_time=f"{row.air_time:%H:%M}", ad_break_label=row.label)

    now = timezone.now()
    advertiser = Advertiser.objects.create(
        company_name=contact_data["company_name"],
        sector_code=brief.get("sector_code") or None,
        city=contact_data.get("city") or None,
        client=client,
    )
    contact = Contact.objects.create(
        advertiser=advertiser,
        full_name=contact_data["full_name"],
        email=contact_data["email"],
        phone=contact_data.get("phone") or None,
        consent_marketing=contact_data.get("consent_marketing", False),
    )
    budget = brief.get("budget_ht")
    request = QuoteRequest.objects.create(
        reference=next_reference(QuoteRequest, "DEM"),
        advertiser=advertiser,
        contact=contact,
        objective=brief["objective"],
        message=data.get("message") or None,
        campaign_brief={
            "objective": brief["objective"],
            "target_segment": brief.get("target_segment") or None,
            "budget_ht": None if budget is None else str(budget),
            "period_start": brief["period_start"].isoformat() if brief.get("period_start") else None,
            "period_end": brief["period_end"].isoformat() if brief.get("period_end") else None,
            "sector_code": brief.get("sector_code") or None,
        },
        plan_snapshot={
            "rate_card_id": str(rate_card.id) if rate_card else None,
            "rate_card_name": rate_card.name if rate_card else None,
            "plan": plan,
        },
        rate_card=rate_card,
        status=QuoteRequest.Status.SOUMISE,
        submitted_at=now,
    )

    token = secrets.token_urlsafe(32)
    expires_at = now + timedelta(days=token_ttl_days())
    TrackingToken.objects.create(
        token_hash=hash_token(token), subject_type=SUBJECT, subject_id=request.id, expires_at=expires_at
    )

    # Accusé de réception : ligne de file persistée SANS le jeton ; l'URL n'est transmise qu'en mémoire.
    notification = notifications.queue_notification(
        notifications.RECEIVED,
        contact.email,
        {"reference": request.reference, "full_name": contact.full_name, "expires_at": expires_at.isoformat()},
    )
    url = f"{settings.PUBLIC_SITE_URL}/demande/{token}"
    transaction.on_commit(
        lambda: notifications.deliver_in_background(notification.pk, lambda: {"tracking_url": url}))
    if client is not None:
        return request, token

    # Espace client : fiche entreprise + lien de connexion envoyé à l'adresse saisie.
    from portal.access import provision_for_request

    client, login_url = provision_for_request(advertiser, contact.email)
    welcome = notifications.queue_notification(
        notifications.PORTAL_WELCOME, contact.email,
        {"company": client.name, "full_name": contact.full_name, "ttl_minutes": 15},
    )
    if settings.DEBUG:
        logging.getLogger("gtvmediasales.portal").warning(
            "[DEV] Espace client de %s - lien : %s", client.name, login_url)
    transaction.on_commit(lambda: notifications.deliver_in_background(
        welcome.pk, lambda: {"login_url": login_url}))
    return request, token


def resolve_tracking_token(token: str) -> QuoteRequest | None:
    """L4 — la demande du jeton s'il est connu, non révoqué, non expiré (sinon ``None``, sans
    distinguer les cas). Incrémente ``use_count`` et ``last_used_at`` de façon atomique."""
    if not token or len(token) > MAX_TOKEN_LENGTH:
        return None
    now = timezone.now()
    with transaction.atomic():
        tracking = (
            TrackingToken.objects.select_for_update()
            .filter(
                token_hash=hash_token(token), subject_type=SUBJECT,
                revoked_at__isnull=True, expires_at__gt=now,
            )
            .first()
        )
        if tracking is None:
            return None
        request = (
            QuoteRequest.objects.select_related("contact", "advertiser")
            .filter(pk=tracking.subject_id, deleted_at__isnull=True)
            .first()
        )
        if request is None:
            return None
        TrackingToken.objects.filter(pk=tracking.pk).update(use_count=F("use_count") + 1, last_used_at=now)
    return request
