# backend/api/serializers.py
"""Entrées de l'espace visiteur public (partie L).

Les clés JSON arrivent déjà converties en snake_case par le parseur (voir ``core/drf/camelcase``).
⚠️ Piège des acronymes : ``budgetHT`` devient ``budget_hT`` (le « T » suit une majuscule : pas de
« _ » inséré). ``VisitorBriefSerializer`` le renomme en ``budget_ht`` ; en sortie, ``present_brief``
émet directement ``budgetHT`` (le rendu laisse intactes les clés contenant une majuscule).
"""

from rest_framework import serializers

from core import validators
from pricing.models import RateCardLine
from quotes.models import QuoteRequest

MAX_SELECTIONS = 100
MAX_QUANTITY = 100_000

# Statuts qu'un commercial peut attribuer (l'écran de la boîte de réception les liste ainsi) :
# ni BROUILLON ni SOUMISE, qui ne s'attribuent pas à la main.
INBOX_STATUS_CHOICES = [
    (value, label)
    for value, label in QuoteRequest.Status.choices
    if value not in (QuoteRequest.Status.BROUILLON, QuoteRequest.Status.SOUMISE)
]


class OptionalText(serializers.CharField):
    def __init__(self, **kwargs):
        super().__init__(required=False, allow_null=True, allow_blank=True, **kwargs)


class VisitorBriefSerializer(serializers.Serializer):
    objective = serializers.CharField(max_length=2000)
    target_segment = OptionalText(max_length=100)
    budget_ht = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=0, required=False, allow_null=True
    )
    period_start = serializers.DateField(required=False, allow_null=True)
    period_end = serializers.DateField(required=False, allow_null=True)
    sector_code = OptionalText(max_length=50, validators=[validators.letters_only])

    def to_internal_value(self, data):
        if isinstance(data, dict) and "budget_hT" in data:  # voir l'en-tête du module
            data = {**data, "budget_ht": data["budget_hT"]}
        return super().to_internal_value(data)

    def validate(self, attrs):
        start, end = attrs.get("period_start"), attrs.get("period_end")
        if start and end and end < start:
            raise serializers.ValidationError(
                {"period_end": "La fin de campagne ne peut pas précéder son début."}
            )
        return attrs


class VisitorContactSerializer(serializers.Serializer):
    company_name = serializers.CharField(max_length=200)
    full_name = serializers.CharField(max_length=150, validators=[validators.full_name])
    email = serializers.EmailField(max_length=150)
    phone = OptionalText(max_length=30)
    city = OptionalText(max_length=100, validators=[validators.letters_only])
    consent_marketing = serializers.BooleanField(default=False)

    def validate_phone(self, value):
        return validators.gabon_phone(value)


class VisitorSelectionSerializer(serializers.Serializer):
    format_id = serializers.UUIDField()
    daypart = serializers.ChoiceField(choices=RateCardLine.Daypart.choices)
    channel = serializers.CharField(max_length=50)
    quantity = serializers.IntegerField(min_value=1, max_value=MAX_QUANTITY)
    ad_break_id = serializers.UUIDField(required=False, allow_null=True)


class VisitorRequestSerializer(serializers.Serializer):
    rate_card_id = serializers.UUIDField(required=False, allow_null=True)
    brief = VisitorBriefSerializer()
    contact = VisitorContactSerializer()
    selections = VisitorSelectionSerializer(many=True, allow_empty=True, max_length=MAX_SELECTIONS)
    message = OptionalText(max_length=5000)

    def validate(self, attrs):
        selections = attrs["selections"]
        if selections and not attrs.get("rate_card_id"):
            raise serializers.ValidationError(
                {"rate_card_id": "Une grille est requise avec des sélections."}
            )
        keys = [(s["format_id"], s["daypart"], s["channel"]) for s in selections]
        if len(keys) != len(set(keys)):
            raise serializers.ValidationError(
                {"selections": "Une même option ne peut être choisie deux fois."}
            )
        return attrs


class InboxQuerySerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=QuoteRequest.Status.choices, required=False)
    q = serializers.CharField(max_length=100, required=False)
    submittedFrom = serializers.DateField(required=False)  # noqa: N815
    submittedTo = serializers.DateField(required=False)  # noqa: N815


class InboxStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=INBOX_STATUS_CHOICES)


class ConvertRequestSerializer(serializers.Serializer):
    client_id = serializers.UUIDField(required=False, allow_null=True)
    title = serializers.CharField(max_length=200, required=False, allow_blank=True)
