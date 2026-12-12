# backend/pricing/serializers.py
import re

from rest_framework import serializers

from catalog.models import Format

from .models import RateCard, RateCardLine

CURRENCY_RE = re.compile(r"^(FCFA|[A-Za-z]{3})$", re.IGNORECASE)


class RateCardLineSerializer(serializers.ModelSerializer):
    """Ligne tarifaire exposée au frontend (``RateCardLineDto``)."""

    format_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = RateCardLine
        fields = (
            "id",
            "format_id",
            "daypart",
            "channel",
            "gross_price",
            "discount_max_pct",
            "currency",
            "is_negotiable",
        )
        read_only_fields = fields


class ActiveRateCardSerializer(serializers.ModelSerializer):
    """``ActiveRateCardDto`` : grille par défaut + lignes."""

    lines = RateCardLineSerializer(many=True, read_only=True)

    class Meta:
        model = RateCard
        fields = ("id", "name", "valid_from", "lines")
        read_only_fields = fields


class RateCardDetailSerializer(serializers.ModelSerializer):
    """Grille d'un projet (``GET /rate-cards/:id``) : même forme que la grille active + statut."""

    lines = RateCardLineSerializer(many=True, read_only=True)

    class Meta:
        model = RateCard
        fields = ("id", "name", "valid_from", "valid_to", "status", "lines")
        read_only_fields = fields


class AdminRateCardSerializer(serializers.ModelSerializer):
    """``AdminRateCardDto`` (+ ``is_default``, utile à l'écran d'administration)."""

    lines = RateCardLineSerializer(many=True, read_only=True)

    class Meta:
        model = RateCard
        fields = (
            "id",
            "name",
            "valid_from",
            "valid_to",
            "status",
            "is_default",
            "created_at",
            "lines",
        )
        read_only_fields = fields


class RateCardCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150)
    valid_from = serializers.DateField()
    valid_to = serializers.DateField(required=False, allow_null=True)

    def validate(self, attrs):
        valid_from = attrs.get("valid_from", getattr(self.instance, "valid_from", None))
        valid_to = attrs.get("valid_to", getattr(self.instance, "valid_to", None))
        if valid_to is not None and valid_from is not None and valid_to <= valid_from:
            raise serializers.ValidationError(
                {"valid_to": "La date de fin doit être postérieure à la date de début."}
            )
        return attrs


class RateCardLineInputSerializer(serializers.Serializer):
    """Création (POST) ou modification (PATCH, ``partial=True``) d'une ligne tarifaire."""

    format_id = serializers.PrimaryKeyRelatedField(
        source="format", queryset=Format.objects.filter(is_active=True)
    )
    daypart = serializers.ChoiceField(choices=RateCardLine.Daypart.choices)
    channel = serializers.CharField(max_length=50)
    gross_price = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0)
    discount_max_pct = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=100, default=0
    )
    currency = serializers.CharField(max_length=4, default="FCFA")
    is_negotiable = serializers.BooleanField(default=True)
    duration_s = serializers.IntegerField(
        min_value=1, max_value=86_400, required=False, allow_null=True
    )

    def validate_currency(self, value: str) -> str:
        if not CURRENCY_RE.match(value):
            raise serializers.ValidationError("Devise attendue : FCFA (ou code ISO à 3 lettres).")
        value = value.upper()
        return "FCFA" if value == "XAF" else value  # le franc CFA s'affiche « FCFA »
