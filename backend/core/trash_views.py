"""Corbeille.

GET    /api/trash                    éléments supprimés, avec leur zone d'origine
                                     (ADMIN et DG : tous ; COMMERCIAL : les siens)
POST   /api/trash/:id/restore        restaure l'élément
DELETE /api/trash/:id                supprime l'élément définitivement
POST   /api/trash/empty              vide la corbeille (définitif)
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
READERS = HasRole("ADMIN", "COMMERCIAL", "DG")  # le DG consulte tout, sans rien modifier


def _visible(user):
    items = TrashItem.objects.all()
    return items if user.role in (Role.ADMIN, Role.DG) else items.filter(deleted_by=user)


class TrashListView(APIView):
    permission_classes = [READERS]

    def get(self, request):
        rows = []
        for item in _visible(request.user).select_related("deleted_by").order_by("-deleted_at"):
            zone, zone_label = trash.zone_of(item.kind)
            rows.append(
                {
                    "id": item.id,
                    "kind": item.kind,
                    "kind_label": item.get_kind_display(),
                    "zone": zone,
                    "zone_label": zone_label,
                    "label": item.label,
                    "deleted_at": item.deleted_at,
                    "deleted_by_name": item.deleted_by.name if item.deleted_by else None,
                }
            )
        return Response(rows)


class TrashRestoreView(APIView):
    permission_classes = [WRITERS]

    def post(self, request, item_id):
        with transaction.atomic():
            item = get_object_or_404(_visible(request.user).select_for_update(), pk=item_id)
            kind, label, object_id = item.kind, item.label, item.object_id
            trash.restore(item)
            write_audit(
                "TRASH_RESTORED",
                entity=kind,
                entity_id=object_id,
                user=request.user,
                request=request,
                after={"label": label},
            )
        return Response({"kind": kind, "label": label})


class TrashItemView(APIView):
    """Suppression définitive d'un élément."""

    permission_classes = [WRITERS]

    def delete(self, request, item_id):
        with transaction.atomic():
            item = get_object_or_404(_visible(request.user).select_for_update(), pk=item_id)
            kind, label, object_id = item.kind, item.label, item.object_id
            trash.purge(item)
            write_audit(
                "TRASH_PURGED",
                entity=kind,
                entity_id=object_id,
                user=request.user,
                request=request,
                before={"label": label},
            )
        return Response(status=204)


class TrashEmptyView(APIView):
    """Vide la corbeille : tout ce que l'utilisateur voit (ou une seule zone avec ``?zone=``)."""

    permission_classes = [WRITERS]

    def post(self, request):
        zone = request.data.get("zone") if isinstance(request.data, dict) else None
        count = 0
        with transaction.atomic():
            for item in _visible(request.user).select_for_update():
                if zone and trash.zone_of(item.kind)[0] != zone:
                    continue
                trash.purge(item)
                count += 1
            write_audit(
                "TRASH_EMPTIED",
                entity="trash",
                user=request.user,
                request=request,
                after={"count": count, "zone": zone},
            )
        return Response({"deleted": count})
