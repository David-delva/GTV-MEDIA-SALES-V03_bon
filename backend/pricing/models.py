"""Grilles tarifaires (C3) — SQL 001, 003, 005, 009."""

from django.conf import settings
from django.db import models
from django.db.models import Q

from catalog.models import Format, Support
from core.models import UUIDModel


class RateCard(UUIDModel):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Brouillon"
        ACTIVE = "ACTIVE", "Active"
        ARCHIVED = "ARCHIVED", "Archivée"

    name = models.CharField(max_length=150)
    valid_from = models.DateField()
    valid_to = models.DateField(null=True, blank=True)  # null : grille en cours
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    is_default = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="rate_cards"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(valid_to__isnull=True) | Q(valid_to__gt=models.F("valid_from")),
                name="chk_rate_card_validity",
            ),
            # Une seule grille par défaut (SQL 009)
            models.UniqueConstraint(
                fields=["is_default"],
                condition=Q(is_default=True),
                name="uq_rate_card_single_default",
            ),
            models.CheckConstraint(
                condition=Q(is_default=False) | Q(status="ACTIVE"),
                name="chk_rate_card_default_active",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class RateCardLine(UUIDModel):
    class Daypart(models.TextChoices):
        PRIME = "PRIME", "Prime"
        DAY = "DAY", "Journée"
        NUIT = "NUIT", "Nuit"
        WEEKEND = "WEEKEND", "Week-end"

    rate_card = models.ForeignKey(RateCard, on_delete=models.CASCADE, related_name="lines")
    format = models.ForeignKey(Format, on_delete=models.PROTECT, related_name="rate_card_lines")
    support = models.ForeignKey(
        Support, on_delete=models.PROTECT, null=True, blank=True, related_name="rate_card_lines"
    )
    daypart = models.CharField(max_length=20, choices=Daypart.choices)
    channel = models.CharField(max_length=50)
    gross_price = models.DecimalField(max_digits=12, decimal_places=2)
    discount_max_pct = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    currency = models.CharField(max_length=4, default="FCFA")
    is_negotiable = models.BooleanField(default=True)
    duration_s = models.PositiveIntegerField(null=True, blank=True)
    condition_note = models.TextField(blank=True, null=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(gross_price__gte=0), name="chk_rcl_gross_price"),
            models.CheckConstraint(
                condition=Q(discount_max_pct__range=(0, 100)), name="chk_rcl_discount_max_pct"
            ),
            models.UniqueConstraint(
                fields=["rate_card", "format", "support", "daypart", "duration_s"],
                name="uq_rate_card_line",
            ),
            models.UniqueConstraint(
                fields=["rate_card", "format", "daypart", "channel"],
                condition=Q(support__isnull=True),
                name="uq_rcl_channel_without_support",
            ),
        ]


class DiscountRule(UUIDModel):
    """Dégressivités et remises conditionnelles (RG-05) : aucune remise hors de cette table."""

    class Type(models.TextChoices):
        VOLUME = "volume", "Volume"
        CONDITIONAL = "conditional", "Conditionnelle"

    rate_card = models.ForeignKey(
        RateCard, on_delete=models.CASCADE, related_name="discount_rules"
    )
    type = models.CharField(max_length=20, choices=Type.choices)
    threshold_qty = models.PositiveIntegerField(null=True, blank=True)
    rate_pct = models.DecimalField(max_digits=5, decimal_places=2)
    conditions = models.JSONField(blank=True, null=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="approved_discount_rules",
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(rate_pct__range=(0, 100)), name="chk_discount_rule_rate_pct"
            ),
        ]


class Coefficient(UUIDModel):
    """Tranches horaires, saisonnalité, urgence (§6.3)."""

    class Type(models.TextChoices):
        DAYPART = "daypart", "Tranche horaire"
        SEASONALITY = "seasonality", "Saisonnalité"
        URGENCY = "urgency", "Urgence"

    rate_card = models.ForeignKey(
        RateCard, on_delete=models.CASCADE, related_name="coefficients"
    )
    type = models.CharField(max_length=20, choices=Type.choices)
    key = models.CharField(max_length=50)  # ex. 'PRIME', '2025-12'
    value = models.DecimalField(max_digits=6, decimal_places=3)
    valid_from = models.DateField()
    valid_to = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["rate_card", "type", "key", "valid_from"], name="uq_coefficient"
            ),
        ]
