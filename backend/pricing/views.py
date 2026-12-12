# backend/pricing/views.py
"""Grilles tarifaires (J2 à J6, J10).

    GET    /api/rate-cards/active                          grille par défaut + lignes (tous rôles)
    GET    /api/rate-cards/:id                             une grille publiée + lignes (tous rôles ;
                                                           brouillons réservés à ADMIN)
    GET    /api/admin/rate-cards                           toutes les grilles (ADMIN)
    POST   /api/rate-cards                                 crée un BROUILLON (ADMIN)
    POST   /api/admin/rate-cards/:id/lines                 ajoute une ligne (ADMIN, brouillon)
    PATCH  /api/admin/rate-cards/:id/lines/:lineId         modifie une ligne (ADMIN, brouillon)
    DELETE /api/admin/rate-cards/:id/lines/:lineId         supprime une ligne (ADMIN, brouillon)
    PATCH  /api/rate-cards/:id/activate                    active le brouillon (ADMIN)
    POST   /api/rate-cards/:id/duplicate                   copie une grille en BROUILLON (ADMIN)
    POST   /api/rate-cards/:id/offers                      crée un Assistant de campagne (ADMIN, brouillon)
    PATCH  /api/rate-cards/:id/offers/:lineId              le modifie (ADMIN, brouillon)
    DELETE /api/rate-cards/:id/offers/:lineId              le met à la corbeille (ADMIN, brouillon)
    PATCH  /api/rate-cards/:id                             modifie un BROUILLON (ADMIN)
    DELETE /api/rate-cards/:id                             supprime un BROUILLON (ADMIN)

Les grilles publiées (ACTIVE / ARCHIVED) sont strictement immuables, y compris via ``offers``.

Chaque action d'administration est inscrite au journal d'audit (J10).
"""

from django.db import IntegrityError, transaction
from django.db.models import Prefetch, ProtectedError
from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role
from core.audit import write_audit
from core.drf.permissions import HasRole
from core.errors import AppError
from core.models import TrashItem
from core.trash import move_to_trash

from .models import RateCard, RateCardLine
from .serializers import (
    ActiveRateCardSerializer,
    AdminRateCardSerializer,
    RateCardCreateSerializer,
    RateCardDetailSerializer,
    RateCardLineInputSerializer,
    RateCardLineSerializer,
)
from .services import activate_rate_card, duplicate_rate_card, ensure_draft, get_default_rate_card

LINES_PREFETCH = Prefetch(
    "lines", queryset=RateCardLine.objects.order_by("format__code", "daypart", "channel", "id")
)


def _line_audit(line: RateCardLine) -> dict:
    """Instantané JSON d'une ligne pour le journal (les Decimal deviennent des chaînes)."""
    return {
        "id": str(line.id),
        "format_id": str(line.format_id),
        "daypart": line.daypart,
        "channel": line.channel,
        "gross_price": str(line.gross_price),
        "discount_max_pct": str(line.discount_max_pct),
        "currency": line.currency,
        "is_negotiable": line.is_negotiable,
    }


class ActiveRateCardView(APIView):
    def get(self, request):
        card = RateCard.objects.prefetch_related(LINES_PREFETCH).get(pk=get_default_rate_card().pk)
        return Response(ActiveRateCardSerializer(card).data)


class RateCardDetailView(APIView):
    """Grille rattachée à un projet : un projet garde SA grille même après l'activation d'une
    nouvelle (l'ancienne est alors archivée). Un brouillon n'est visible que d'un ADMIN, et seule
    une grille en brouillon peut être modifiée ou supprimée."""

    def get_permissions(self):
        return [IsAuthenticated()] if self.request.method == "GET" else [HasRole("ADMIN")()]

    def get(self, request, card_id):
        qs = RateCard.objects.prefetch_related(LINES_PREFETCH)
        if request.user.role != Role.ADMIN:
            qs = qs.exclude(status=RateCard.Status.DRAFT)
        return Response(RateCardDetailSerializer(get_object_or_404(qs, pk=card_id)).data)

    def patch(self, request, card_id):
        with transaction.atomic():
            card = get_object_or_404(RateCard.objects.select_for_update(), pk=card_id)
            ensure_draft(card)
            serializer = RateCardCreateSerializer(instance=card, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            data = serializer.validated_data
            before = {
                "name": card.name,
                "valid_from": card.valid_from.isoformat(),
                "valid_to": card.valid_to.isoformat() if card.valid_to else None,
            }
            fields = []
            for field in ("name", "valid_from", "valid_to"):
                if field in data and getattr(card, field) != data[field]:
                    setattr(card, field, data[field])
                    fields.append(field)
            if fields:
                card.save(update_fields=fields)
                write_audit(
                    "RATE_CARD_UPDATED",
                    entity="rate_card",
                    entity_id=card.id,
                    user=request.user,
                    request=request,
                    before=before,
                    after={
                        "name": card.name,
                        "valid_from": card.valid_from.isoformat(),
                        "valid_to": card.valid_to.isoformat() if card.valid_to else None,
                    },
                )
        card = RateCard.objects.prefetch_related(LINES_PREFETCH).get(pk=card.pk)
        return Response(AdminRateCardSerializer(card).data)

    def delete(self, request, card_id):
        with transaction.atomic():
            card = get_object_or_404(RateCard.objects.select_for_update(), pk=card_id)
            ensure_draft(card)
            before = {"name": card.name, "valid_from": card.valid_from.isoformat()}
            try:
                with transaction.atomic():
                    card.delete()
            except ProtectedError:
                raise AppError(
                    409,
                    "RATE_CARD_IN_USE",
                    "Cette grille est rattachée à des projets existants et ne peut pas être supprimée.",
                ) from None
            write_audit(
                "RATE_CARD_DELETED",
                entity="rate_card",
                entity_id=card_id,
                user=request.user,
                request=request,
                before=before,
            )
        return Response(status=204)


class AdminRateCardListView(APIView):
    permission_classes = [HasRole("ADMIN")]

    def get(self, request):
        cards = RateCard.objects.prefetch_related(LINES_PREFETCH).order_by("-created_at")
        return Response(AdminRateCardSerializer(cards, many=True).data)


class RateCardCreateView(APIView):
    permission_classes = [HasRole("ADMIN")]

    def post(self, request):
        serializer = RateCardCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            card = RateCard.objects.create(
                created_by=request.user, status=RateCard.Status.DRAFT, **serializer.validated_data
            )
            write_audit(
                "RATE_CARD_CREATED",
                entity="rate_card",
                entity_id=card.id,
                user=request.user,
                request=request,
                after={"name": card.name, "valid_from": card.valid_from.isoformat()},
            )
        return Response({"id": card.id}, status=201)


class RateCardLinesView(APIView):
    permission_classes = [HasRole("ADMIN")]
    draft_only = True

    def post(self, request, card_id):
        serializer = RateCardLineInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            card = get_object_or_404(RateCard.objects.select_for_update(), pk=card_id)
            if self.draft_only:
                ensure_draft(card)
            try:
                with transaction.atomic():  # savepoint : un doublon n'abîme pas la transaction
                    line = RateCardLine.objects.create(rate_card=card, **serializer.validated_data)
            except IntegrityError:
                raise AppError(
                    409,
                    "DUPLICATE_RATE_CARD_LINE",
                    "Une ligne existe déjà pour ce format, cette tranche et ce canal.",
                ) from None
            write_audit(
                "RATE_CARD_LINE_ADDED",
                entity="rate_card",
                entity_id=card.id,
                user=request.user,
                request=request,
                after=_line_audit(line),
            )
        return Response(RateCardLineSerializer(line).data, status=201)


class RateCardLineDetailView(APIView):
    permission_classes = [HasRole("ADMIN")]
    draft_only = True

    def patch(self, request, card_id, line_id):
        serializer = RateCardLineInputSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            card = get_object_or_404(RateCard.objects.select_for_update(), pk=card_id)
            if self.draft_only:
                ensure_draft(card)
            line = get_object_or_404(RateCardLine, pk=line_id, rate_card=card)
            before = _line_audit(line)
            for field, value in serializer.validated_data.items():
                setattr(line, field, value)
            try:
                with transaction.atomic():
                    line.save()
            except IntegrityError:
                raise AppError(
                    409,
                    "DUPLICATE_RATE_CARD_LINE",
                    "Une ligne existe déjà pour ce format, cette tranche et ce canal.",
                ) from None
            write_audit(
                "RATE_CARD_LINE_UPDATED",
                entity="rate_card",
                entity_id=card.id,
                user=request.user,
                request=request,
                before=before,
                after=_line_audit(line),
            )
        return Response(RateCardLineSerializer(line).data)

    def delete(self, request, card_id, line_id):
        with transaction.atomic():
            card = get_object_or_404(RateCard.objects.select_for_update(), pk=card_id)
            if self.draft_only:
                ensure_draft(card)
            line = get_object_or_404(
                RateCardLine.objects.select_related("format"), pk=line_id, rate_card=card
            )
            before = _line_audit(line)
            label = f"{line.format.label} · {line.channel} · {line.get_daypart_display()} — grille « {card.name} »"
            move_to_trash(
                [line], kind=TrashItem.Kind.RATE_CARD_LINE, label=label, user=request.user
            )
            write_audit(
                "RATE_CARD_LINE_REMOVED",
                entity="rate_card",
                entity_id=card.id,
                user=request.user,
                request=request,
                before=before,
            )
        return Response(status=204)


class AssistantOfferListView(RateCardLinesView):
    pass


class AssistantOfferDetailView(RateCardLineDetailView):
    pass


class RateCardDuplicateView(APIView):
    permission_classes = [HasRole("ADMIN")]

    def post(self, request, card_id):
        card = duplicate_rate_card(card_id, user=request.user, request=request)
        return Response({"id": card.id, "name": card.name}, status=201)


class RateCardActivateView(APIView):
    permission_classes = [HasRole("ADMIN")]

    def patch(self, request, card_id):
        card = activate_rate_card(card_id, user=request.user, request=request)
        return Response({"id": card.id, "status": card.status, "is_default": card.is_default})
