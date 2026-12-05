"""Disponibilités des créneaux.

    GET  /api/availability?start=AAAA-MM-JJ&days=14           occupation jour par jour
    GET  /api/availability/detail?channel=&daypart=&date=     devis occupant un créneau
    GET  /api/availability/capacities                         capacités
    PUT  /api/availability/capacities                         fixe ou retire une capacité (ADMIN)
"""

from datetime import date

from django.utils import timezone
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.audit import write_audit
from core.drf.permissions import HasRole
from core.errors import AppError

from . import booking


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
        return Response(booking.day_detail(
            request.user, params.get("channel") or "", params.get("daypart") or "",
            _date(params.get("date"), timezone.localdate()),
        ))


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
        write_audit("SLOT_CAPACITY_SET", entity="slot_capacity", user=request.user, request=request,
                    after=dict(data))
        return Response(booking.list_capacities())
