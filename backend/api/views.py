# backend/api/views.py
"""Espace visiteur public (L1 à L6) et boîte de réception interne.

    GET   /api/public/catalog                        AllowAny
    POST  /api/public/scoring/batch                  AllowAny, limité par IP
    POST  /api/public/quote-requests                 AllowAny, limité par IP -> {reference, trackingToken}
    GET   /api/public/quote-requests/:token          AllowAny, limité par IP
    GET   /api/visitor/quote-requests                ADMIN, COMMERCIAL (filtres : status, q, submittedFrom, submittedTo)
    PATCH /api/visitor/quote-requests/:ref/status    ADMIN, COMMERCIAL
    POST  /api/visitor/quote-requests/:ref/convert   ADMIN, COMMERCIAL : crée le projet (+ client)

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

from core.audit import write_audit
from core.drf.permissions import HasRole
from core.drf.throttling import PublicQuoteSubmitThrottle, PublicReadThrottle, PublicScoringThrottle
from core.errors import AppError
from core.models import TrashItem
from core.trash import soft_delete_to_trash
from pricing.models import RateCard
from quotes import services
from quotes.models import Quote, QuoteRequest
from scoring.serializers import ScoringBatchSerializer
from scoring.services import score_options
from scoring.views import batch_response

from .catalog import catalog_payload
from .conversion import convert_visitor_request
from .serializers import (
    ConvertRequestSerializer,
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
        return Response(catalog_payload())


class PublicScoringBatchView(PublicView):
    throttle_classes = [PublicScoringThrottle]

    def post(self, request):
        serializer = ScoringBatchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if not data.get("rate_card_id"):
            raise AppError(400, "VALIDATION_ERROR", "rateCardId : champ obligatoire")
        card = get_object_or_404(RateCard, pk=data["rate_card_id"], status=RateCard.Status.ACTIVE)
        return batch_response(
            score_options(data["options"], data.get("target_segment") or None, card)
        )


class PublicQuoteRequestCreateView(PublicView):
    throttle_classes = [PublicQuoteSubmitThrottle]

    def post(self, request):
        serializer = VisitorRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        quote_request, token = services.create_visitor_request(serializer.validated_data)
        return Response({"reference": quote_request.reference, "tracking_token": token}, status=201)


def _portal_access(qr: QuoteRequest) -> str:
    """Espace client du demandeur : ``none`` (fiche pas encore créée par GTV, ou pas d'accès),
    ``invited`` (accès ouvert, compte à activer) ou ``active`` (compte activé).
    Le porteur du jeton a lui-même saisi cette adresse : rien d'autre n'est révélé."""
    from portal.accounts import find_user  # import tardif : portal importe api
    from portal.models import ACTIVE_MEMBERSHIP

    client_id = qr.advertiser.client_id
    person = find_user(qr.contact.email) if client_id and qr.contact.email else None
    if person is None or not person.is_active:
        return "none"
    if not person.memberships.filter(ACTIVE_MEMBERSHIP, client_id=client_id).exists():
        return "none"
    return "active" if person.is_activated else "invited"


def _tracked(qr: QuoteRequest) -> dict:
    return {
        "reference": qr.reference,
        "status": qr.status,
        "submitted_at": qr.submitted_at,
        "brief": services.present_brief(qr.campaign_brief),
        "plan": services.present_plan(qr.plan_snapshot),
        "portal_access": _portal_access(qr),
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


INBOX_ROLES = HasRole("ADMIN", "COMMERCIAL")  # modifier une demande : pas le DG
INBOX_READERS = HasRole(
    "ADMIN", "COMMERCIAL", "DG"
)  # le DG consulte les demandes sans les modifier


class InboxListView(APIView):
    permission_classes = [INBOX_READERS]

    def get(self, request):
        query = InboxQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        p = query.validated_data
        qs = (
            QuoteRequest.objects.filter(deleted_at__isnull=True)
            .select_related("contact", "advertiser", "project", "advertiser__client")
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
                    "project_id": qr.project_id,
                    "project_reference": qr.project.reference if qr.project_id else None,
                    "client_id": qr.advertiser.client_id,
                    "client_name": qr.advertiser.client.name if qr.advertiser.client_id else None,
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
                QuoteRequest.objects.select_for_update(),
                reference=reference,
                deleted_at__isnull=True,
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


class InboxDeleteView(APIView):
    """Supprime une demande : elle va dans la corbeille (zone « Demandes de devis »)."""

    permission_classes = [INBOX_ROLES]

    def delete(self, request, reference):
        with transaction.atomic():
            qr = get_object_or_404(
                QuoteRequest.objects.select_for_update(),
                reference=reference,
                deleted_at__isnull=True,
            )
            if qr.quotes.filter(status__in=(Quote.Status.SENT, Quote.Status.ACCEPTED)).exists():
                raise AppError(
                    409,
                    "REQUEST_IN_USE",
                    "Cette demande a un devis envoyé ou accepté : "
                    "refusez ou annulez d'abord ce devis.",
                )
            soft_delete_to_trash(
                qr,
                kind=TrashItem.Kind.QUOTE_REQUEST,
                user=request.user,
                label=f"Demande {qr.reference} · {qr.advertiser.company_name}",
            )
            write_audit(
                "VISITOR_REQUEST_DELETED",
                entity="quote_request",
                entity_id=qr.id,
                user=request.user,
                request=request,
                before={"reference": qr.reference, "status": qr.status},
            )
        return Response(status=204)


class InboxConvertView(APIView):
    permission_classes = [INBOX_ROLES]

    def post(self, request, reference):
        serializer = ConvertRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        project, skipped = convert_visitor_request(
            reference, serializer.validated_data, user=request.user, request=request
        )
        return Response(
            {
                "project_id": project.id,
                "project_reference": project.reference,
                "client_id": project.client_id,
                "skipped_lines": skipped,
                "requester_access": project.requester_access,
                "requester_warning": project.requester_warning,
            },
            status=201,
        )


class InboxQuoteView(APIView):
    """Transforme une demande visiteur en devis (brouillon) prêt à être modifié et envoyé."""

    permission_classes = [INBOX_ROLES]

    def post(self, request, reference):
        from quotes.sales import create_quote_from_visitor_request

        serializer = ConvertRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        quote, skipped = create_quote_from_visitor_request(
            reference, serializer.validated_data, user=request.user, request=request
        )
        return Response(
            {
                "quote_id": quote.id,
                "quote_reference": quote.reference,
                "project_id": quote.project_id,
                "client_id": quote.client_id,
                "skipped_lines": skipped,
                "requester_access": getattr(quote, "requester_access", "none"),
                "requester_warning": getattr(quote, "requester_warning", None),
            },
            status=201,
        )
