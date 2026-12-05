"""Corbeille.

    GET  /api/trash                    éléments supprimés (ADMIN : tous ; COMMERCIAL : les siens)
    POST /api/trash/:id/restore        restaure l'élément
"""

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role

from . import trash
from .audit import write_audit
from .drf.permissions import HasRole
from .models import TrashItem

WRITERS = HasRole("ADMIN", "COMMERCIAL")


def _visible(user):
    items = TrashItem.objects.all()
    return items if user.role == Role.ADMIN else items.filter(deleted_by=user)


class TrashListView(APIView):
    permission_classes = [WRITERS]

    def get(self, request):
        return Response([
            {"id": item.id, "kind": item.kind, "kind_label": item.get_kind_display(), "label": item.label,
             "deleted_at": item.deleted_at,
             "deleted_by_name": item.deleted_by.name if item.deleted_by else None}
            for item in _visible(request.user).select_related("deleted_by").order_by("-deleted_at")
        ])


class TrashRestoreView(APIView):
    permission_classes = [WRITERS]

    def post(self, request, item_id):
        with transaction.atomic():
            item = get_object_or_404(_visible(request.user).select_for_update(), pk=item_id)
            kind, label, object_id = item.kind, item.label, item.object_id
            trash.restore(item)
            write_audit("TRASH_RESTORED", entity=kind, entity_id=object_id, user=request.user, request=request,
                        after={"label": label})
        return Response({"kind": kind, "label": label})
