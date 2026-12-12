"""Devis officiels (R2).

GET   /api/quotes                         devis en cours (?status=, ?clientId=, ?q=)
                                          ?scope=orders : commandes sans projet ; ?scope=all : tout
POST  /api/quotes                         devis direct pour un client, sans projet (WRITERS)
GET   /api/projects/:id/quotes            versions du devis d'un projet
POST  /api/projects/:id/quotes            génère une nouvelle version (WRITERS)
GET   /api/quotes/:id                     détail + lignes
PATCH /api/quotes/:id                     modifie un devis non accepté (WRITERS)
DELETE /api/quotes/:id                    supprime un devis ni accepté ni remplacé (WRITERS)
POST  /api/quotes/:id/send                envoie au client (WRITERS)
POST  /api/quotes/:id/decision            saisit l'accord / le refus du client (WRITERS)
GET   /api/quotes/:id/pdf                 PDF
PUT   /api/quotes/:id/schedule            programme la diffusion d'une commande (WRITERS)
POST  /api/quotes/:id/cancel              annule une commande et rend ses places (ADMIN)
"""

from django.db.models import Prefetch, Q
from django.http import HttpResponse
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from billing import pdf
from billing.models import Invoice
from core.drf.permissions import HasRole
from projects.services import get_visible_project

from . import sales
from .models import Quote
from .serializers import (
    CancelOrderSerializer,
    DirectQuoteSerializer,
    QuoteDecisionSerializer,
    QuoteDetailSerializer,
    QuoteSerializer,
    QuoteUpdateSerializer,
    ScheduleSerializer,
)

WRITERS = HasRole("ADMIN", "COMMERCIAL")


def _with_relations(qs):
    return qs.prefetch_related(
        "lines",
        "lines__ad_break",
        Prefetch("invoices", queryset=Invoice.objects.order_by("-created_at")),
    )


def pdf_response(content: bytes, filename: str, *, download: bool = False) -> HttpResponse:
    response = HttpResponse(content, content_type="application/pdf")
    disposition = "attachment" if download else "inline"
    response["Content-Disposition"] = f'{disposition}; filename="{filename}"'
    response["Cache-Control"] = "private, no-store"
    return response


class QuoteListView(APIView):
    def get_permissions(self):
        return [IsAuthenticated()] if self.request.method == "GET" else [WRITERS()]

    def post(self, request):
        serializer = DirectQuoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        quote = sales.create_direct_quote(
            serializer.validated_data, user=request.user, request=request
        )
        return Response(QuoteDetailSerializer(_detail(request.user, quote.pk)).data, status=201)

    def get(self, request):
        sales.expire_overdue_quotes()
        scopes = {"orders": sales.direct_orders, "all": sales.all_quotes}
        qs = _with_relations(
            scopes.get(request.query_params.get("scope"), sales.pending_quotes)(request.user)
        )
        status = request.query_params.get("status")
        if status in Quote.Status.values:
            qs = qs.filter(status=status)
        client_id = request.query_params.get("clientId")
        if client_id:
            qs = qs.filter(client_id=client_id)
        search = (request.query_params.get("q") or "").strip()
        if search:
            qs = qs.filter(
                Q(reference__icontains=search)
                | Q(client__name__icontains=search)
                | Q(project__title__icontains=search)
                | Q(project__reference__icontains=search)
                | Q(subject__icontains=search)
            )
        return Response(QuoteSerializer(qs.order_by("-created_at")[:500], many=True).data)


class ProjectQuotesView(APIView):
    def get_permissions(self):
        return [IsAuthenticated()] if self.request.method == "GET" else [WRITERS()]

    def get(self, request, project_id):
        sales.expire_overdue_quotes()
        project = get_visible_project(request.user, project_id)
        qs = _with_relations(sales.visible_quotes(request.user).filter(project=project)).order_by(
            "-version"
        )
        return Response(QuoteSerializer(qs, many=True).data)

    def post(self, request, project_id):
        quote = sales.create_quote_from_project(project_id, user=request.user, request=request)
        quote = _with_relations(
            Quote.objects.select_related("client", "project", "project__owner")
        ).get(pk=quote.pk)
        return Response(QuoteDetailSerializer(quote).data, status=201)


def _detail(user, quote_id):
    return _with_relations(sales.visible_quotes(user)).get(
        pk=sales.get_visible_quote(user, quote_id).pk
    )


class QuoteDetailView(APIView):
    def get_permissions(self):
        return [IsAuthenticated()] if self.request.method == "GET" else [WRITERS()]

    def get(self, request, quote_id):
        sales.expire_overdue_quotes()
        return Response(QuoteDetailSerializer(_detail(request.user, quote_id)).data)

    def patch(self, request, quote_id):
        serializer = QuoteUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        sales.update_draft_quote(
            quote_id, serializer.validated_data, user=request.user, request=request
        )
        return Response(QuoteDetailSerializer(_detail(request.user, quote_id)).data)

    def delete(self, request, quote_id):
        sales.delete_quote(quote_id, user=request.user, request=request)
        return Response(status=204)


class QuoteSendView(APIView):
    permission_classes = [WRITERS]

    def post(self, request, quote_id):
        quote, emailed = sales.send_quote(quote_id, user=request.user, request=request)
        data = QuoteDetailSerializer(_detail(request.user, quote_id)).data
        return Response(
            {**data, "email_sent": emailed, "portal_warning": sales.portal_warning(quote)}
        )


class QuoteDecisionView(APIView):
    permission_classes = [WRITERS]

    def post(self, request, quote_id):
        serializer = QuoteDecisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        sales.staff_decide(
            quote_id, data["decision"], data.get("reason"), user=request.user, request=request
        )
        return Response(QuoteDetailSerializer(_detail(request.user, quote_id)).data)


class QuotePdfView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, quote_id):
        quote = _detail(request.user, quote_id)
        return pdf_response(
            pdf.quote_pdf(quote),
            f"{quote.reference}.pdf",
            download=request.query_params.get("download") == "1",
        )


class QuoteScheduleView(APIView):
    permission_classes = [WRITERS]

    def put(self, request, quote_id):
        serializer = ScheduleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        sales.schedule_order(
            quote_id, serializer.validated_data["lines"], user=request.user, request=request
        )
        return Response(QuoteDetailSerializer(_detail(request.user, quote_id)).data)


class QuoteCancelView(APIView):
    permission_classes = [HasRole("ADMIN")]

    def post(self, request, quote_id):
        serializer = CancelOrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        sales.cancel_order(
            quote_id, serializer.validated_data["reason"], user=request.user, request=request
        )
        return Response(QuoteDetailSerializer(_detail(request.user, quote_id)).data)
