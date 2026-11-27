# backend/audience/views.py
"""Segments d'audience (J7, J8) — connexion requise, tous rôles.

Les paramètres d'URL restent en camelCase (``?formatId=…``) : seul le corps JSON est converti.
"""

from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from pricing.models import RateCard, RateCardLine

from .models import AudienceDataset
from .services import segments_for_rate_card


class SegmentsQuerySerializer(serializers.Serializer):
    formatId = serializers.UUIDField()  # noqa: N815 (nom du paramètre d'URL, camelCase)
    daypart = serializers.ChoiceField(choices=RateCardLine.Daypart.choices)
    channel = serializers.CharField(max_length=50)


class RateCardQuerySerializer(serializers.Serializer):
    rateCardId = serializers.UUIDField()  # noqa: N815


class SegmentsView(APIView):
    """``GET /audience/segments?formatId&daypart&channel`` -> ``string[]``."""

    def get(self, request):
        query = SegmentsQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data
        segments = (
            AudienceDataset.objects.filter(
                format_id=params["formatId"],
                daypart=params["daypart"],
                channel=params["channel"],
            )
            .order_by("target_segment")
            .values_list("target_segment", flat=True)
            .distinct()
        )
        return Response(list(segments))


class AllSegmentsView(APIView):
    """``GET /audience/segments/all?rateCardId`` -> ``string[]``."""

    def get(self, request):
        query = RateCardQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        card = get_object_or_404(RateCard, pk=query.validated_data["rateCardId"])
        return Response(segments_for_rate_card(card.id))
