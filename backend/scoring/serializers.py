# backend/scoring/serializers.py
from rest_framework import serializers

from pricing.models import RateCardLine

MAX_OPTIONS_PER_BATCH = 500


class ScoringOptionSerializer(serializers.Serializer):
    format_id = serializers.UUIDField()
    daypart = serializers.ChoiceField(choices=RateCardLine.Daypart.choices)
    channel = serializers.CharField(max_length=50)


class ScoringBatchSerializer(serializers.Serializer):
    """Corps de ``POST /scoring/batch`` (clés reçues en camelCase, lues ici en snake_case)."""

    options = ScoringOptionSerializer(many=True, allow_empty=True, max_length=MAX_OPTIONS_PER_BATCH)
    target_segment = serializers.CharField(
        max_length=100, required=False, allow_null=True, allow_blank=True
    )
    rate_card_id = serializers.UUIDField(required=False, allow_null=True)
