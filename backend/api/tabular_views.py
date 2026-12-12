"""Exports et imports de tableaux.

    POST /api/export                              {format: xlsx|pdf, title, columns, rows} -> fichier
                                                  (compte GTV ou espace client : le fichier reprend
                                                  uniquement les données envoyées, déjà affichées)
    POST /api/import/clients                      fichier Excel -> crée ou complète des fiches (WRITERS)
    POST /api/admin/import/formats                crée ou modifie des formats (ADMIN)
    POST /api/admin/rate-cards/:id/import         lignes d'une grille en brouillon (ADMIN)

Une ligne invalide est signalée avec son numéro ; les lignes valides sont enregistrées.
"""

import io
import re

from django.db import IntegrityError, transaction
from django.db.models.functions import Lower
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.authentication import SessionAuthentication
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from catalog.models import Format
from catalog.serializers import FormatInputSerializer
from core import tabular
from core.audit import write_audit
from core.drf.permissions import HasRole
from core.errors import AppError
from crm.models import Client
from crm.serializers import ClientCreateSerializer, ClientUpdateSerializer
from crm.views import create_client, update_client
from portal.auth import PortalAuthentication
from pricing.models import RateCard, RateCardLine
from pricing.serializers import RateCardLineInputSerializer
from pricing.services import ensure_draft

MAX_EXPORT_BYTES = 3 * 1024 * 1024
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class ExportParser(JSONParser):
    """JSON plus volumineux que la limite générale (un tableau complet), clés inchangées."""

    def parse(self, stream, media_type=None, parser_context=None):
        raw = stream.read(MAX_EXPORT_BYTES + 1)
        if len(raw) > MAX_EXPORT_BYTES:
            raise AppError(
                413,
                "PAYLOAD_TOO_LARGE",
                "Tableau trop volumineux : filtrez-le avant de l'exporter.",
            )
        return super().parse(io.BytesIO(raw), media_type, parser_context)


class ExportSerializer(serializers.Serializer):
    format = serializers.ChoiceField(choices=("xlsx", "pdf"))
    title = serializers.CharField(max_length=100)
    columns = serializers.ListField(
        child=serializers.CharField(max_length=100), min_length=1, max_length=30
    )
    rows = serializers.ListField(
        child=serializers.ListField(child=serializers.JSONField(allow_null=True)), max_length=5000
    )

    def validate(self, attrs):
        width = len(attrs["columns"])
        for row in attrs["rows"]:
            if len(row) != width or any(
                isinstance(v, (dict, list)) or len(str(v)) > 4000 for v in row
            ):
                raise serializers.ValidationError({"rows": "Ligne invalide."})
        return attrs


class ExportView(APIView):
    authentication_classes = [SessionAuthentication, PortalAuthentication]
    permission_classes = [IsAuthenticated]
    parser_classes = [ExportParser]

    def post(self, request):
        serializer = ExportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        build, mime = (
            (tabular.to_xlsx, XLSX)
            if data["format"] == "xlsx"
            else (tabular.to_pdf, "application/pdf")
        )
        try:
            content = build(data["title"], data["columns"], data["rows"])
        except Exception as exc:  # mise en page impossible (cellule plus haute qu'une page…)
            raise AppError(400, "EXPORT_FAILED", "Ce tableau n'a pas pu être exporté.") from exc
        slug = (
            re.sub(r"[^A-Za-z0-9]+", "-", tabular.ascii_text(data["title"])).strip("-").lower()
            or "export"
        )
        response = HttpResponse(content, content_type=mime)
        response["Content-Disposition"] = f'attachment; filename="{slug}.{data["format"]}"'
        response["Cache-Control"] = "private, no-store"
        return response


def _first_error(errors) -> str:
    while isinstance(errors, (dict, list)) and errors:
        errors = next(iter(errors.values())) if isinstance(errors, dict) else errors[0]
    return str(errors)


def _run(rows, handle) -> Response:
    created = updated = 0
    problems = []
    for number, item in rows:
        try:
            with transaction.atomic():
                if handle(item) == "created":
                    created += 1
                else:
                    updated += 1
        except AppError as exc:
            problems.append({"row": number, "message": exc.message})
        except serializers.ValidationError as exc:
            field = next(iter(exc.detail), "") if isinstance(exc.detail, dict) else ""
            problems.append(
                {"row": number, "message": f"{field} : {_first_error(exc.detail)}".strip(" :")}
            )
        except IntegrityError:
            problems.append({"row": number, "message": "Doublon ou valeur incompatible."})
    return Response(
        {
            "created": created,
            "updated": updated,
            "errors": problems[:100],
            "error_count": len(problems),
        }
    )


def _valid(serializer_class, data, **kwargs) -> dict:
    serializer = serializer_class(data=data, **kwargs)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


CLIENT_COLUMNS = {
    "name": ("Nom du client", "nom", "client"),
    "full_name": ("Nom complet",),
    "sector": ("Secteur d'activité", "secteur"),
    "legal_name": ("Raison sociale",),
    "phone": ("Téléphone", "tel", "numéro de téléphone"),
    "email": ("E-mail", "adresse e-mail", "courriel"),
    "address": ("Adresse",),
    "civility": ("Civilité",),
    "client_type": ("Type de client",),
    "postal_code": ("Code postal",),
    "city": ("Ville",),
    "country": ("Pays",),
    "rccm": ("RCCM",),
    "tax_id": ("NIF",),
    "vat_number": ("Numéro TVA", "n° tva", "numéro de TVA"),
    "legal_form": ("Forme juridique",),
}


class ImportView(APIView):
    parser_classes = [MultiPartParser]


class ClientImportView(ImportView):
    permission_classes = [HasRole("ADMIN", "COMMERCIAL")]

    def post(self, request):
        rows = tabular.read_xlsx(request.FILES.get("file"), CLIENT_COLUMNS)

        def handle(item):
            name = item.get("name") or item.get("legal_name") or item.get("full_name")
            existing = (
                Client.objects.annotate(lname=Lower("name")).filter(lname=name.lower()).first()
                if name
                else None
            )
            if existing:  # complète la fiche : une cellule vide n'efface rien
                data = _valid(
                    ClientUpdateSerializer, {k: v for k, v in item.items() if k != "name"}
                )
                update_client(existing.id, data, request=request, action="CLIENT_IMPORTED")
                return "updated"
            create_client(_valid(ClientCreateSerializer, item), request=request)
            return "created"

        return _run(rows, handle)


FORMAT_COLUMNS = {
    "code": ("Code",),
    "label": ("Libellé", "nom", "format"),
    "category": ("Catégorie",),
    "duration_sec": ("Durée (s)", "durée", "durée en secondes"),
}


class FormatImportView(ImportView):
    permission_classes = [HasRole("ADMIN")]

    def post(self, request):
        rows = tabular.read_xlsx(request.FILES.get("file"), FORMAT_COLUMNS)

        def handle(item):
            if "category" in item:
                item["category"] = tabular.normalize(item["category"]).upper()
            existing = Format.objects.filter(code=item.get("code", "").upper()).first()
            data = _valid(FormatInputSerializer, item, partial=existing is not None)
            fmt = existing or Format()
            for field, value in data.items():
                setattr(fmt, field, value)
            fmt.save()
            write_audit(
                "FORMAT_IMPORTED",
                entity="format",
                entity_id=fmt.id,
                user=request.user,
                request=request,
                after={"code": fmt.code, "label": fmt.label},
            )
            return "updated" if existing else "created"

        return _run(rows, handle)


RATE_COLUMNS = {
    "format": ("Format", "code format", "code"),
    "daypart": ("Période", "tranche", "tranche horaire"),
    "channel": ("Chaîne", "chaîne / support", "canal"),
    "gross_price": ("Tarif brut", "prix brut", "prix"),
    "discount_max_pct": ("Remise max (%)", "remise max", "remise maximale"),
    "currency": ("Devise",),
}
DAYPART_NAMES = {
    "journee": "DAY",
    "day": "DAY",
    "prime": "PRIME",
    "primetime": "PRIME",
    "nuit": "NUIT",
    "weekend": "WEEKEND",
}


class RateLineImportView(ImportView):
    permission_classes = [HasRole("ADMIN")]

    def post(self, request, card_id):
        card = get_object_or_404(RateCard, pk=card_id)
        ensure_draft(card)
        rows = tabular.read_xlsx(request.FILES.get("file"), RATE_COLUMNS)
        formats = {}
        for fmt in Format.objects.filter(is_active=True):
            formats[tabular.normalize(fmt.label)] = fmt
            formats[tabular.normalize(fmt.code)] = fmt

        def handle(item):
            locked = RateCard.objects.select_for_update().get(pk=card.pk)
            ensure_draft(locked)
            fmt = formats.get(tabular.normalize(item.pop("format", "")))
            if fmt is None:
                raise AppError(400, "UNKNOWN_FORMAT", "Format inconnu ou inactif.")
            item["format_id"] = str(fmt.id)
            item["daypart"] = DAYPART_NAMES.get(
                tabular.normalize(item.get("daypart")), item.get("daypart", "")
            )
            for field in ("gross_price", "discount_max_pct"):
                if field in item:
                    item[field] = re.sub(r"[\s%]", "", item[field]).replace(",", ".")
            data = _valid(RateCardLineInputSerializer, item)
            existing = RateCardLine.objects.filter(
                rate_card=locked,
                format=fmt,
                daypart=data["daypart"],
                channel=data["channel"],
                support__isnull=True,
            ).first()
            line = existing or RateCardLine(rate_card=locked)
            for field, value in data.items():
                setattr(line, field, value)
            line.save()
            write_audit(
                "RATE_CARD_LINE_IMPORTED",
                entity="rate_card",
                entity_id=locked.id,
                user=request.user,
                request=request,
                after={
                    "format": fmt.code,
                    "daypart": line.daypart,
                    "channel": line.channel,
                    "gross_price": str(line.gross_price),
                },
            )
            return "updated" if existing else "created"

        return _run(rows, handle)
