# backend/catalog/views.py
"""``GET /api/formats`` (J1) — formats actifs, connexion requise (tous rôles)."""

from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Format
from .serializers import FormatSerializer


class FormatListView(APIView):
    def get(self, request):
        formats = Format.objects.filter(is_active=True).order_by("category", "duration_sec", "code")
        return Response(FormatSerializer(formats, many=True).data)
