# backend/catalog/views.py
"""Formats publicitaires.

    GET   /api/formats                     formats actifs (tous rôles connectés)       J1
    GET   /api/admin/formats               tous les formats + nombre de lignes (ADMIN)
    POST  /api/admin/formats               crée un format (ADMIN)
    PATCH /api/admin/formats/:id           modifie / active / désactive (ADMIN)
    PUT   /api/admin/formats/:id/image     ajoute ou remplace le visuel (ADMIN, multipart)
    GET   /api/public/formats/:id/image    visuel du format (public)

POST /api/admin/formats accepte du JSON, ou du multipart avec le visuel dans ``image``.

Un format n'est jamais supprimé (lignes tarifaires, audiences et devis y font référence) :
on le désactive. Un format inactif disparaît du catalogue public et des listes de saisie.
"""

from django.db import IntegrityError, transaction
from django.db.models import Count, F
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from core.audit import write_audit
from core.drf.camelcase import underscoreize
from core.drf.parsers import CamelCaseJSONParser
from core.drf.permissions import HasRole
from core.errors import AppError

from .images import prepare_image, save_image
from .models import Format, FormatImage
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


def _admin_response(fmt: Format) -> Response:
    fmt.line_count = fmt.rate_card_lines.count()
    fmt.image_digest = (
        FormatImage.objects.filter(format=fmt).values_list("digest", flat=True).first()
    )
    return Response(AdminFormatSerializer(fmt).data)


class FormatListView(APIView):
    def get(self, request):
        formats = Format.objects.filter(is_active=True).order_by("category", "duration_sec", "code")
        return Response(FormatSerializer(formats, many=True).data)


class AdminFormatListCreateView(APIView):
    permission_classes = [HasRole("ADMIN")]
    parser_classes = [CamelCaseJSONParser, MultiPartParser]

    def get(self, request):
        formats = Format.objects.annotate(
            line_count=Count("rate_card_lines"), image_digest=F("image__digest")
        ).order_by("-is_active", "category", "duration_sec", "code")
        return Response(AdminFormatSerializer(formats, many=True).data)

    def post(self, request):
        payload, content = request.data, None
        if request.content_type.startswith("multipart/"):
            payload = underscoreize(request.POST.dict())
            if "image" in request.FILES:
                content = prepare_image(request.FILES["image"])  # refusée : aucun format créé
        serializer = FormatInputSerializer(data=payload)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if Format.objects.filter(code=data["code"]).exists():
            raise _code_taken()
        try:
            with transaction.atomic():
                fmt = Format.objects.create(**data)
                digest = save_image(fmt, content) if content else None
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
        fmt.line_count, fmt.image_digest = 0, digest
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
        return _admin_response(fmt)


class AdminFormatImageView(APIView):
    permission_classes = [HasRole("ADMIN")]
    parser_classes = [MultiPartParser]

    def put(self, request, format_id):
        fmt = get_object_or_404(Format, pk=format_id)
        content = prepare_image(request.FILES.get("image"))
        with transaction.atomic():
            digest = save_image(fmt, content)
            write_audit(
                "FORMAT_IMAGE_UPDATED",
                entity="format",
                entity_id=fmt.id,
                user=request.user,
                request=request,
                after={"code": fmt.code, "image_digest": digest},
            )
        return _admin_response(fmt)


class PublicFormatImageView(APIView):
    authentication_classes: list = []
    permission_classes = [AllowAny]

    def get(self, request, format_id):
        image = get_object_or_404(FormatImage, format_id=format_id)
        response = HttpResponse(bytes(image.content), content_type="image/webp")
        # L'URL change avec l'image (?v=empreinte) : le navigateur peut la garder en cache
        response["Cache-Control"] = "public, max-age=86400"
        response["X-Content-Type-Options"] = "nosniff"
        return response
