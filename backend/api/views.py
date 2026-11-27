# backend/api/views.py
"""Espace visiteur public (L1 à L6) et boîte de réception interne.

    GET   /api/public/catalog                        AllowAny
    POST  /api/public/scoring/batch                  AllowAny, limité par IP
    POST  /api/public/quote-requests                 AllowAny, limité par IP -> {reference, trackingToken}
    GET   /api/public/quote-requests/:token          AllowAny, limité par IP
    GET   /api/visitor/quote-requests                ADMIN, COMMERCIAL (filtres : status, q, submittedFrom, submittedTo)
    PATCH /api/visitor/quote-requests/:ref/status    ADMIN, COMMERCIAL

CSRF et visiteurs anonymes (L3). Les vues publiques déclarent ``authentication_classes = []`` :
la session n'est JAMAIS lue, la requête est toujours anonyme, et DRF n'applique donc pas le CSRF
(il ne le fait que pour les requêtes authentifiées par session). C'est voulu et sans danger :
un site tiers ne peut, au pire, que soumettre une demande anonyme, comme n'importe quel
visiteur — sans jamais agir « au nom » d'un commercial connecté, dont le cookie de session est
ignoré ici. Le spam est freiné par la limitation de débit par IP (5 demandes/heure).
À l'inverse, les routes ``/visitor/*`` (authentifiées par session) exigent le jeton CSRF.
"""

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from audience.services import segments_for_rate_card
from core.audit import write_audit
from core.drf.permissions import HasRole
from core.drf.throttling import PublicQuoteSubmitThrottle, PublicReadThrottle, PublicScoringThrottle
from core.errors import AppError
from pricing.models import RateCard
from pricing.services import get_default_rate_card
from quotes import services
from quotes.models import QuoteRequest
from scoring.serializers import ScoringBatchSerializer
from scoring.services import score_options
from scoring.views import batch_response

from .serializers import (
    InboxQuerySerializer,
    InboxStatusSerializer,
    VisitorRequestSerializer,
)


class PublicView(APIView):
    authentication_classes: list = []  # jamais de session : voir l'en-tête du module
    permission_classes = [AllowAny]


class PublicCatalogView(PublicView):
    throttle_classes = [PublicReadThrottle]

    def get(self, request):
        try:
            card = get_default_rate_card()
        except AppError:  # pas de grille : le site public l'affiche, ce n'est pas une erreur
            return Response({"rate_card": None, "lines": [], "segments": []})
        lines = (
            card.lines.filter(format__is_active=True)
            .select_related("format")
            .order_by("format__category", "format__duration_sec", "format__code", "daypart", "channel")
        )
        # NB : ``discount_max_pct`` (remise maximale négociable) n'est volontairement PAS exposé
        # au public : c'est une donnée commerciale interne.
        return Response(
            {
                "rate_card": {"id": card.id, "name": card.name, "valid_from": card.valid_from},
                "lines": [
                    {
                        "format_id": ln.format_id,
                        "format_label": ln.format.label,
                        "category": ln.format.category,
                        "duration_sec": ln.format.duration_sec,
                        "daypart": ln.daypart,
                        "channel": ln.channel,
                        "gross_price": ln.gross_price,
                        "currency": ln.currency,
                    }
                    for ln in lines
                ],
                "segments": segments_for_rate_card(card.id),
            }
        )


class PublicScoringBatchView(PublicView):
    throttle_classes = [PublicScoringThrottle]

    def post(self, request):
        serializer = ScoringBatchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if not data.get("rate_card_id"):
            raise AppError(400, "VALIDATION_ERROR", "rateCardId : champ obligatoire")
        card = get_object_or_404(RateCard, pk=data["rate_card_id"], status=RateCard.Status.ACTIVE)
        return batch_response(score_options(data["options"], data.get("target_segment") or None, card))


class PublicQuoteRequestCreateView(PublicView):
    throttle_classes = [PublicQuoteSubmitThrottle]

    def post(self, request):
        serializer = VisitorRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        quote_request, token = services.create_visitor_request(serializer.validated_data)
        return Response({"reference": quote_request.reference, "tracking_token": token}, status=201)


def _tracked(qr: QuoteRequest) -> dict:
    return {
        "reference": qr.reference,
        "status": qr.status,
        "submitted_at": qr.submitted_at,
        "brief": services.present_brief(qr.campaign_brief),
        "plan": services.present_plan(qr.plan_snapshot),
    }


class PublicQuoteRequestTrackView(PublicView):
    throttle_classes = [PublicReadThrottle]

    def get(self, request, token):
        qr = services.resolve_tracking_token(token)
        if qr is None:
            raise NotFound()  # inconnu, expiré ou révoqué : même réponse
        response = Response(_tracked(qr))
        response["Cache-Control"] = "no-store"
        return response


INBOX_ROLES = HasRole("ADMIN", "COMMERCIAL")  # données personnelles des prospects : pas VIEWER


class InboxListView(APIView):
    permission_classes = [INBOX_ROLES]

    def get(self, request):
        query = InboxQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        p = query.validated_data
        qs = (
            QuoteRequest.objects.filter(deleted_at__isnull=True)
            .select_related("contact", "advertiser")
            .order_by("-submitted_at", "-id")
        )
        if "status" in p:
            qs = qs.filter(status=p["status"])
        if "submittedFrom" in p:
            qs = qs.filter(submitted_at__date__gte=p["submittedFrom"])
        if "submittedTo" in p:
            qs = qs.filter(submitted_at__date__lte=p["submittedTo"])
        if p.get("q"):
            q = p["q"]
            qs = qs.filter(
                Q(reference__icontains=q)
                | Q(advertiser__company_name__icontains=q)
                | Q(contact__full_name__icontains=q)
                | Q(contact__email__icontains=q)
            )
        return Response(
            [
                {
                    **_tracked(qr),
                    "objective": qr.objective,
                    "company_name": qr.advertiser.company_name,
                    "full_name": qr.contact.full_name,
                    "email": qr.contact.email,
                    "phone": qr.contact.phone,
                }
                for qr in qs
            ]
        )


class InboxStatusView(APIView):
    permission_classes = [INBOX_ROLES]

    def patch(self, request, reference):
        serializer = InboxStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        new_status = serializer.validated_data["status"]
        with transaction.atomic():
            qr = get_object_or_404(
                QuoteRequest.objects.select_for_update(), reference=reference, deleted_at__isnull=True
            )
            before = qr.status
            if before != new_status:
                qr.status = new_status
                qr.save(update_fields=["status"])
                write_audit(
                    "VISITOR_REQUEST_STATUS_CHANGED",
                    entity="quote_request",
                    entity_id=qr.id,
                    user=request.user,
                    request=request,
                    before={"status": before},
                    after={"status": new_status},
                )
        return Response({"reference": qr.reference, "status": qr.status})
