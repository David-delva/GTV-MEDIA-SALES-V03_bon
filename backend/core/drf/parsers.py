# backend/core/drf/parsers.py
"""Lecture du JSON entrant (tâches H4 et H5).

* camelCase -> snake_case sur toutes les clés.
* Taille maximale du corps = ``DATA_UPLOAD_MAX_MEMORY_SIZE`` (100 ko). DRF lit le flux sans
  passer par ce réglage Django : la limite est donc appliquée ici, y compris sans
  ``Content-Length`` (413 ``PAYLOAD_TOO_LARGE``).
* JSON invalide -> ``ParseError`` DRF -> 400 ``INVALID_JSON`` (voir exceptions.py).

Les paramètres d'URL (``?formatId=...``) ne sont PAS convertis : lire ``request.query_params``
avec le nom camelCase envoyé par le frontend.
"""

import io

from django.conf import settings
from rest_framework.parsers import JSONParser

from core.errors import AppError

from .camelcase import underscoreize


class CamelCaseJSONParser(JSONParser):
    def parse(self, stream, media_type=None, parser_context=None):
        limit = settings.DATA_UPLOAD_MAX_MEMORY_SIZE
        if limit is not None:
            raw = stream.read(limit + 1)
            if len(raw) > limit:
                raise AppError(
                    413,
                    "PAYLOAD_TOO_LARGE",
                    f"Corps de requête trop volumineux (maximum {limit // 1024} ko)",
                )
            stream = io.BytesIO(raw)
        return underscoreize(super().parse(stream, media_type, parser_context))
