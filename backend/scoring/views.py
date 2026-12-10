# backend/scoring/views.py
"""``POST /api/scoring/batch`` (J9) — connexion requise, tous rôles."""

from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role
from pricing.models import RateCard
from pricing.services import get_default_rate_card

from .serializers import ScoringBatchSerializer
from .services import is_degraded, score_options


def batch_response(results: list[dict]) -> Response:
    """206 = mode dégradé (au moins une option non COMPLET) : le frontend l'accepte et affiche
    l'avertissement ; ce n'est pas une erreur."""
    return Response(results, status=206 if is_degraded(results) else 200)


class ScoringBatchView(APIView):
    def post(self, request):
        serializer = ScoringBatchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if data.get("rate_card_id"):
            qs = RateCard.objects.all()
            if request.user.role != Role.ADMIN:
                qs = qs.exclude(status=RateCard.Status.DRAFT)
            rate_card = get_object_or_404(qs, pk=data["rate_card_id"])
        else:
            rate_card = get_default_rate_card()
        results = score_options(data["options"], data.get("target_segment") or None, rate_card)
        return batch_response(results)
