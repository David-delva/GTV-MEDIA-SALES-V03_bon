# backend/core/views.py
"""Vues transverses de l'API : santé (H8) et route inconnue (H6)."""

import logging

from django.db import Error as DatabaseError
from django.db import connection
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
    renderer_classes,
    throttle_classes,
)
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .drf.renderers import CamelCaseJSONRenderer

logger = logging.getLogger("gtvmediasales.api")


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([])
@renderer_classes([CamelCaseJSONRenderer])  # pas d'enveloppe {data} : format historique d'Express
def health(request):
    """``GET /api/health`` -> ``{status:'ok', database:'up'}`` ou 503 ``degraded``."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except DatabaseError:
        logger.warning("Health check : base de données injoignable", exc_info=True)
        return Response({"status": "degraded", "database": "down"}, status=503)
    return Response({"status": "ok", "database": "up"})


class ApiNotFoundView(APIView):
    """Toute route inconnue sous ``/api/`` -> 404 JSON au format commun (tâche H6).

    Doit rester la DERNIÈRE route de ``gtvmediasales/api_urls.py``.
    """

    authentication_classes: list = []
    permission_classes = [AllowAny]

    def initial(self, request, *args, **kwargs):
        raise NotFound()
