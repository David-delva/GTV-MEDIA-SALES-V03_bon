"""Disponibilités des créneaux.

GET  /api/availability?start=AAAA-MM-JJ&days=14           occupation jour par jour
GET  /api/availability/detail?channel=&daypart=&date=     devis occupant un créneau
GET  /api/availability/capacities                         capacités
PUT  /api/availability/capacities                         fixe ou retire une capacité (ADMIN)
GET  /api/ad-breaks            POST (ADMIN)               écrans publicitaires
PATCH/DELETE /api/ad-breaks/:id (ADMIN)                   modifie, désactive, met à la corbeille
GET  /api/ad-breaks/options                               écrans proposables pour une ligne de devis
GET  /api/public/ad-breaks                                idem, site public et espace client
GET  /api/rundown?date=&options=1                         conducteur de diffusion du jour
"""

import uuid
from datetime import date

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from catalog.models import Format
from core.audit import write_audit
from core.drf.permissions import HasRole
from core.errors import AppError

from . import booking
from .models import AdBreak


def _date(value: str | None, default: date) -> date:
    if not value:
        return default
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        parsed = None
    if parsed is None or not 2000 <= parsed.year <= 2100:
        raise AppError(400, "INVALID_DATE", "Date invalide.")
    return parsed


def _uuid(value: str | None):
    if not value:
        return None
    try:
        return uuid.UUID(value)
    except ValueError:
        raise AppError(400, "VALIDATION_ERROR", "Identifiant invalide.") from None


class AvailabilityView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        start = _date(request.query_params.get("start"), timezone.localdate())
        try:
            days = int(request.query_params.get("days") or 14)
        except ValueError:
            days = 14
        return Response(booking.calendar(start, days))


class AvailabilityDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        params = request.query_params
        return Response(
            booking.day_detail(
                request.user,
                params.get("channel") or "",
                params.get("daypart") or "",
                _date(params.get("date"), timezone.localdate()),
                _uuid(params.get("adBreak")),
            )
        )


class CapacitySerializer(serializers.Serializer):
    channel = serializers.CharField(max_length=50)
    daypart = serializers.CharField(max_length=20)
    spots_per_day = serializers.IntegerField(min_value=1, max_value=10000, allow_null=True)


class CapacityView(APIView):
    def get_permissions(self):
        return [IsAuthenticated()] if self.request.method == "GET" else [HasRole("ADMIN")()]

    def get(self, request):
        return Response(booking.list_capacities())

    def put(self, request):
        serializer = CapacitySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        booking.set_capacity(data["channel"], data["daypart"], data["spots_per_day"])
        write_audit(
            "SLOT_CAPACITY_SET",
            entity="slot_capacity",
            user=request.user,
            request=request,
            after=dict(data),
        )
        return Response(booking.list_capacities())


class AdBreakSerializer(serializers.ModelSerializer):
    air_time = serializers.TimeField(format="%H:%M", input_formats=["%H:%M"])
    days = serializers.ListField(
        child=serializers.IntegerField(min_value=0, max_value=6), required=False, max_length=7
    )
    duration_s = serializers.IntegerField(min_value=1, max_value=3600)

    class Meta:
        model = AdBreak
        fields = (
            "id",
            "channel",
            "daypart",
            "label",
            "air_time",
            "days",
            "duration_s",
            "is_active",
        )

    def validate_days(self, value):
        return sorted(set(value))

    def validate(self, attrs):
        row = self.instance
        channel = attrs.get("channel", row.channel if row else None)
        daypart = attrs.get("daypart", row.daypart if row else None)
        moved = row is None or (channel, daypart) != (row.channel, row.daypart)
        if moved and (channel, daypart) not in {
            (c["channel"], c["daypart"]) for c in booking.list_capacities()
        }:
            raise AppError(
                400,
                "UNKNOWN_SLOT",
                "Cette chaîne et cette tranche n'existent dans aucune grille tarifaire.",
            )
        if row is not None and moved and row.lines.exists():
            raise AppError(
                409,
                "AD_BREAK_USED",
                "Cet écran figure sur des devis : sa chaîne et sa tranche ne changent plus.",
            )
        days = attrs.get("days", row.days if row else [])
        if daypart == booking.WEEKEND and days and not set(days) & {5, 6}:
            raise AppError(
                400, "VALIDATION_ERROR", "Un écran de week-end passe le samedi ou le dimanche."
            )
        return attrs


class AdBreakListView(APIView):
    def get_permissions(self):
        return [IsAuthenticated()] if self.request.method == "GET" else [HasRole("ADMIN")()]

    def get(self, request):
        return Response(AdBreakSerializer(AdBreak.objects.all(), many=True).data)

    def post(self, request):
        serializer = AdBreakSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = serializer.save()
        write_audit(
            "AD_BREAK_CREATED",
            entity="ad_break",
            entity_id=row.id,
            user=request.user,
            request=request,
            after={"label": booking.break_label(row)},
        )
        return Response(AdBreakSerializer(row).data, status=201)


class AdBreakDetailView(APIView):
    permission_classes = [HasRole("ADMIN")]

    def patch(self, request, break_id):
        with transaction.atomic():
            row = get_object_or_404(AdBreak.objects.select_for_update(), pk=break_id)
            serializer = AdBreakSerializer(row, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            data = serializer.validated_data
            new_duration = data.get("duration_s", row.duration_s)
            new_days = data.get("days", row.days)
            if new_duration < row.duration_s or new_days != row.days:
                booking.validate_break_update(row, new_duration_s=new_duration, new_days=new_days)
            row = serializer.save()
            write_audit(
                "AD_BREAK_UPDATED",
                entity="ad_break",
                entity_id=row.id,
                user=request.user,
                request=request,
                after={
                    "label": booking.break_label(row),
                    "active": row.is_active,
                    "duration_s": row.duration_s,
                    "days": row.days,
                },
            )
        return Response(AdBreakSerializer(row).data)

    def delete(self, request, break_id):
        row = get_object_or_404(AdBreak, pk=break_id)
        booking.delete_break(row, user=request.user)
        write_audit(
            "AD_BREAK_DELETED",
            entity="ad_break",
            entity_id=break_id,
            user=request.user,
            request=request,
        )
        return Response(status=204)


def _options(params, *, exclude_quote=None) -> list[dict]:
    format_id = _uuid(params.get("formatId"))
    fmt = Format.objects.filter(pk=format_id).first() if format_id else None
    try:
        quantity = min(max(int(params.get("quantity") or 1), 1), 100000)
    except ValueError:
        quantity = 1
    start, end = params.get("start"), params.get("end")
    return booking.break_options(
        params.get("channel") or "",
        params.get("daypart") or "",
        fmt,
        quantity,
        _date(start, timezone.localdate()) if start else None,
        _date(end, timezone.localdate()) if end else None,
        exclude_quote=exclude_quote,
    )


class AdBreakOptionsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(
            _options(
                request.query_params, exclude_quote=_uuid(request.query_params.get("excludeQuote"))
            )
        )


class PublicAdBreakView(APIView):
    """Horaires proposés au visiteur : jamais le nom des annonceurs ni le temps restant."""

    authentication_classes: list = []
    permission_classes = [AllowAny]

    def get(self, request):
        return Response(_options(request.query_params))


class RundownView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        day = _date(request.query_params.get("date"), timezone.localdate())
        return Response(
            booking.day_rundown(
                request.user, day, include_options=request.query_params.get("options") == "1"
            )
        )
