# backend/crm/views.py
"""Clients (K1, K9).

    GET   /api/clients                       clients actifs (tous rôles)
    GET   /api/admin/clients                 tous les clients + nombre de projets (ADMIN)
    POST  /api/admin/clients                 crée un client (ADMIN)
    PATCH /api/admin/clients/:id/active      active / désactive (ADMIN)
"""

from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from core.audit import write_audit
from core.drf.permissions import HasRole

from .models import Client
from .serializers import (
    ActiveFlagSerializer,
    AdminClientSerializer,
    ClientCreateSerializer,
    ClientSerializer,
)


class ClientListView(APIView):
    def get(self, request):
        clients = Client.objects.filter(is_active=True).order_by("name")
        return Response(ClientSerializer(clients, many=True).data)


class AdminClientListCreateView(APIView):
    permission_classes = [HasRole("ADMIN")]

    def get(self, request):
        clients = Client.objects.annotate(project_count=Count("projects")).order_by("name")
        return Response(AdminClientSerializer(clients, many=True).data)

    def post(self, request):
        serializer = ClientCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        with transaction.atomic():
            client = Client.objects.create(name=data["name"], sector=data.get("sector") or None)
            write_audit(
                "CLIENT_CREATED",
                entity="client",
                entity_id=client.id,
                user=request.user,
                request=request,
                after={"name": client.name, "sector": client.sector},
            )
        client.project_count = 0
        return Response(AdminClientSerializer(client).data, status=201)


class AdminClientActiveView(APIView):
    permission_classes = [HasRole("ADMIN")]

    def patch(self, request, client_id):
        serializer = ActiveFlagSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        is_active = serializer.validated_data["is_active"]
        with transaction.atomic():
            client = get_object_or_404(Client.objects.select_for_update(), pk=client_id)
            if client.is_active != is_active:
                client.is_active = is_active
                client.save(update_fields=["is_active"])
                write_audit(
                    "CLIENT_ACTIVATED" if is_active else "CLIENT_DEACTIVATED",
                    entity="client",
                    entity_id=client.id,
                    user=request.user,
                    request=request,
                    before={"is_active": not is_active},
                    after={"is_active": is_active},
                )
        return Response({"id": client.id, "is_active": client.is_active})
