# backend/core/drf/renderers.py
"""Rendu JSON de l'API (tâches H3 et H4).

* ``EnvelopeJSONRenderer`` (rendu par défaut) : succès -> ``{"data": ...}`` ;
  les erreurs (statut >= 400) sont déjà au format ``{"error": ...}`` grâce au gestionnaire
  d'exceptions et ne sont PAS enveloppées une seconde fois ; 204 -> corps vide.
* ``CamelCaseJSONRenderer`` : camelCase sans enveloppe (ex. ``/api/health``).

Pour renvoyer une erreur depuis une vue, lever ``AppError`` (ne pas construire
``Response(..., status=400)`` à la main : le format ne serait pas garanti).
"""

from rest_framework.renderers import JSONRenderer

from .camelcase import camelize


class CamelCaseJSONRenderer(JSONRenderer):
    def render(self, data, accepted_media_type=None, renderer_context=None):
        return super().render(camelize(data), accepted_media_type, renderer_context)


class EnvelopeJSONRenderer(CamelCaseJSONRenderer):
    def render(self, data, accepted_media_type=None, renderer_context=None):
        response = (renderer_context or {}).get("response")
        status = getattr(response, "status_code", 200)
        if status == 204:
            return b""
        payload = data if status >= 400 else {"data": data}
        return super().render(payload, accepted_media_type, renderer_context)
