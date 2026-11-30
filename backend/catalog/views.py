# backend/catalog/views.py
"""Formats publicitaires.

    GET   /api/formats                     formats actifs (tous rôles connectés)       J1
    GET   /api/admin/formats               tous les formats + nombre de lignes (ADMIN)
    POST  /api/admin/formats               crée un format (ADMIN)
    PATCH /api/admin/formats/:id           modifie / active / désactive (ADMIN)

Un format n'est jamais supprimé (lignes tarifaires, audiences et devis y font référence) :
on le désactive. Un format inactif disparaît du catalogue public et des listes de saisie.
"""

from django.db import IntegrityError, transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from core.audit import write_audit
from core.drf.permissions import HasRole
from core.errors import AppError

from .models import Format
from .serializers import AdminFormatSerializer, FormatInputSerializer, FormatSerializer


def _code_taken() -> AppError:
    return AppError(409, "FORMAT_CODE_ALREADY_USED", "Un format existe déjà avec ce code.")


def _snapshot(fmt: Format) -> dict:
    return {
        "code": fmt.code,
        "label": fmt.label,
        "category": fmt.category,
        "duration_sec": fmt.duration_sec,
        "is_active": fmt.is_active,
    }


class FormatListView(APIView):
    def get(self, request):
        formats = Format.objects.filter(is_active=True).order_by("category", "duration_sec", "code")
        return Response(FormatSerializer(formats, many=True).data)


class AdminFormatListCreateView(APIView):
    permission_classes = [HasRole("ADMIN")]

    def get(self, request):
        formats = Format.objects.annotate(line_count=Count("rate_card_lines")).order_by(
            "-is_active", "category", "duration_sec", "code"
        )
        return Response(AdminFormatSerializer(formats, many=True).data)

    def post(self, request):
        serializer = FormatInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if Format.objects.filter(code=data["code"]).exists():
            raise _code_taken()
        try:
            with transaction.atomic():
                fmt = Format.objects.create(**data)
                write_audit(
                    "FORMAT_CREATED",
                    entity="format",
                    entity_id=fmt.id,
                    user=request.user,
                    request=request,
                    after=_snapshot(fmt),
                )
        except IntegrityError:  # création simultanée du même code
            raise _code_taken() from None
        fmt.line_count = 0
        return Response(AdminFormatSerializer(fmt).data, status=201)


class AdminFormatDetailView(APIView):
    permission_classes = [HasRole("ADMIN")]

    def patch(self, request, format_id):
        serializer = FormatInputSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        with transaction.atomic():
            fmt = get_object_or_404(Format.objects.select_for_update(), pk=format_id)
            if "code" in data and data["code"] != fmt.code:
                if Format.objects.filter(code=data["code"]).exclude(pk=fmt.pk).exists():
                    raise _code_taken()
            before = _snapshot(fmt)
            for field, value in data.items():
                setattr(fmt, field, value)
            try:
                with transaction.atomic():
                    fmt.save()
            except IntegrityError:
                raise _code_taken() from None
            write_audit(
                "FORMAT_UPDATED",
                entity="format",
                entity_id=fmt.id,
                user=request.user,
                request=request,
                before=before,
                after=_snapshot(fmt),
            )
        fmt.line_count = fmt.rate_card_lines.count()
        return Response(AdminFormatSerializer(fmt).data)
