# backend/crm/views.py
"""Clients (K1, K9).

    GET   /api/clients                       clients actifs (tous rôles)
    POST  /api/clients                       crée un client actif (ADMIN, COMMERCIAL) : depuis
                                             le formulaire « Nouveau projet »
    GET   /api/admin/clients                 tous les clients + nombre de projets (ADMIN)
    POST  /api/admin/clients                 crée un client (ADMIN)
    PATCH /api/admin/clients/:id             modifie le nom / secteur (ADMIN)
    PATCH /api/admin/clients/:id/active      active / désactive (ADMIN)
"""

from django.db import transaction
from django.db.models import Count
from django.db.models.functions import Lower
from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.audit import write_audit
from core.drf.permissions import HasRole
from core.errors import AppError

from .models import Client
from .serializers import (
    ActiveFlagSerializer,
    AdminClientSerializer,
    ClientCreateSerializer,
    ClientSerializer,
    ClientUpdateSerializer,
)


def create_client(data: dict, *, request) -> Client:
    """Crée un client ; refuse un doublon de nom (insensible à la casse) pour éviter de
    disperser les projets d'un même annonceur sur plusieurs fiches."""
    name = data["name"].strip()
    if Client.objects.annotate(lname=Lower("name")).filter(lname=name.lower()).exists():
        raise AppError(409, "CLIENT_ALREADY_EXISTS", "Un client porte déjà ce nom.")
    with transaction.atomic():
        client = Client.objects.create(name=name, sector=(data.get("sector") or "").strip() or None)
        write_audit(
            "CLIENT_CREATED",
            entity="client",
            entity_id=client.id,
            user=request.user,
            request=request,
            after={"name": client.name, "sector": client.sector},
        )
    return client


class ClientListView(APIView):
    def get_permissions(self):
        return [IsAuthenticated()] if self.request.method == "GET" else [HasRole("ADMIN", "COMMERCIAL")()]

    def get(self, request):
        clients = Client.objects.filter(is_active=True).order_by("name")
        return Response(ClientSerializer(clients, many=True).data)

    def post(self, request):
        serializer = ClientCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        client = create_client(serializer.validated_data, request=request)
        return Response(ClientSerializer(client).data, status=201)


class AdminClientListCreateView(APIView):
    permission_classes = [HasRole("ADMIN")]

    def get(self, request):
        clients = Client.objects.annotate(project_count=Count("projects")).order_by("name")
        return Response(AdminClientSerializer(clients, many=True).data)

    def post(self, request):
        serializer = ClientCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        client = create_client(serializer.validated_data, request=request)
        client.project_count = 0
        return Response(AdminClientSerializer(client).data, status=201)


class AdminClientDetailView(APIView):
    permission_classes = [HasRole("ADMIN")]

    def patch(self, request, client_id):
        serializer = ClientUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        with transaction.atomic():
            client = get_object_or_404(Client.objects.select_for_update(), pk=client_id)
            before = {"name": client.name, "sector": client.sector}
            if "name" in data:
                name = data["name"].strip()
                duplicate = (
                    Client.objects.annotate(lname=Lower("name"))
                    .filter(lname=name.lower())
                    .exclude(pk=client.pk)
                    .exists()
                )
                if duplicate:
                    raise AppError(409, "CLIENT_ALREADY_EXISTS", "Un client porte déjà ce nom.")
                client.name = name
            if "sector" in data:
                client.sector = (data["sector"] or "").strip() or None
            client.save(update_fields=["name", "sector"])
            write_audit(
                "CLIENT_UPDATED",
                entity="client",
                entity_id=client.id,
                user=request.user,
                request=request,
                before=before,
                after={"name": client.name, "sector": client.sector},
            )
        client.project_count = client.projects.count()
        return Response(AdminClientSerializer(client).data)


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
