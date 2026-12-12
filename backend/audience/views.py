# backend/audience/views.py
"""Segments d'audience (J7, J8) — lecture : tout utilisateur connecté ; ``POST /audience/segments``
``{name}`` crée un segment (ADMIN, COMMERCIAL).

Les paramètres d'URL restent en camelCase (``?formatId=…``) : seul le corps JSON est converti.
"""

from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role
from core.audit import write_audit
from core.drf.permissions import HasRole
from pricing.models import RateCard, RateCardLine

from .models import AudienceDataset
from .services import add_segment, segment_choices


class SegmentsQuerySerializer(serializers.Serializer):
    formatId = serializers.UUIDField()  # noqa: N815 (nom du paramètre d'URL, camelCase)
    daypart = serializers.ChoiceField(choices=RateCardLine.Daypart.choices)
    channel = serializers.CharField(max_length=50)


class RateCardQuerySerializer(serializers.Serializer):
    rateCardId = serializers.UUIDField()  # noqa: N815


class SegmentCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)

    def validate_name(self, value: str) -> str:
        return " ".join(value.split())


class SegmentsView(APIView):
    """``GET /audience/segments?formatId&daypart&channel`` -> ``string[]``."""

    def get_permissions(self):
        if self.request.method == "POST":
            return [HasRole("ADMIN", "COMMERCIAL")()]
        return super().get_permissions()

    def post(self, request):
        serializer = SegmentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        name, created = add_segment(serializer.validated_data["name"], user=request.user)
        if created:
            write_audit(
                "SEGMENT_CREATED",
                entity="setting",
                entity_id=None,
                user=request.user,
                request=request,
                after={"segment": name},
            )
        return Response({"name": name}, status=201 if created else 200)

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
        qs = RateCard.objects.all()
        if request.user.role != Role.ADMIN:
            qs = qs.exclude(status=RateCard.Status.DRAFT)
        card = get_object_or_404(qs, pk=query.validated_data["rateCardId"])
        return Response(segment_choices(card.id))
