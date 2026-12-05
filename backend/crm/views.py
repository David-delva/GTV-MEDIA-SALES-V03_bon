# backend/crm/views.py
"""Clients (K1, K9).

    GET   /api/clients                       clients actifs (tous rôles)
    POST  /api/clients                       crée un client actif (ADMIN, COMMERCIAL) : depuis
                                             le formulaire « Nouveau projet »
    GET   /api/admin/clients                 tous les clients + nombre de projets (ADMIN)
    POST  /api/admin/clients                 crée un client (ADMIN)
    PATCH /api/admin/clients/:id             modifie la fiche (ADMIN)
    GET   /api/clients/:id                   fiche entreprise complète (tous rôles)
    PATCH /api/clients/:id                   modifie la fiche, facturation comprise (ADMIN, COMMERCIAL)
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
    BILLING_FIELDS,
    ActiveFlagSerializer,
    AdminClientSerializer,
    ClientCreateSerializer,
    ClientDetailSerializer,
    ClientSerializer,
    ClientUpdateSerializer,
)

EDITABLE_FIELDS = ("name", "sector", *BILLING_FIELDS, "consent_marketing")


def _clean(value):
    return value.strip() or None if isinstance(value, str) else value


def client_snapshot(client: Client) -> dict:
    return {field: getattr(client, field) for field in EDITABLE_FIELDS}


def _name_taken(name: str, exclude_pk=None) -> bool:
    qs = Client.objects.annotate(lname=Lower("name")).filter(lname=name.lower())
    if exclude_pk is not None:
        qs = qs.exclude(pk=exclude_pk)
    return qs.exists()


def create_client(data: dict, *, request) -> Client:
    """Crée un client ; refuse un doublon de nom (insensible à la casse) pour éviter de
    disperser les projets d'un même annonceur sur plusieurs fiches."""
    name = data["name"].strip()
    if _name_taken(name):
        raise AppError(409, "CLIENT_ALREADY_EXISTS", "Un client porte déjà ce nom.")
    with transaction.atomic():
        extra = {f: _clean(data[f]) for f in BILLING_FIELDS if f in data}
        if not extra.get("country"):
            extra.pop("country", None)
        client = Client.objects.create(name=name, sector=_clean(data.get("sector") or ""), **extra)
        write_audit(
            "CLIENT_CREATED",
            entity="client",
            entity_id=client.id,
            user=request.user,
            request=request,
            after={"name": client.name, "sector": client.sector},
        )
    return client


def update_client(client_id, data: dict, *, request, user=None, action: str = "CLIENT_UPDATED") -> Client:
    """Modifie une fiche (verrouillée) : nom unique, champs vides -> NULL. ``user`` : auteur à
    journaliser (``None`` pour une modification faite par le client depuis son espace)."""
    with transaction.atomic():
        client = get_object_or_404(Client.objects.select_for_update(), pk=client_id)
        before = client_snapshot(client)
        if "name" in data:
            name = data["name"].strip()
            if _name_taken(name, exclude_pk=client.pk):
                raise AppError(409, "CLIENT_ALREADY_EXISTS", "Un client porte déjà ce nom.")
            client.name = name
        for field in ("sector", *BILLING_FIELDS):
            if field in data:
                setattr(client, field, _clean(data[field] or ""))
        if not client.country:
            client.country = "Gabon"
        if "consent_marketing" in data:
            client.consent_marketing = data["consent_marketing"]
        client.save()
        after = client_snapshot(client)
        changed = {k: v for k, v in after.items() if before[k] != v}
        if changed:
            write_audit(
                action,
                entity="client",
                entity_id=client.id,
                user=user if user is not None else request.user,
                request=request,
                before={k: before[k] for k in changed},
                after=changed,
            )
    return client


class ClientListView(APIView):
    def get_permissions(self):
        return [IsAuthenticated()] if self.request.method == "GET" else [HasRole("ADMIN", "COMMERCIAL")()]

    def get(self, request):
        if request.query_params.get("details") == "1":  # tableau des clients : fiches completes
            clients = Client.objects.annotate(project_count=Count("projects")).order_by("name")
            return Response(AdminClientSerializer(clients, many=True).data)
        clients = Client.objects.filter(is_active=True).order_by("name")
        return Response(ClientSerializer(clients, many=True).data)

    def post(self, request):
        serializer = ClientCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        client = create_client(serializer.validated_data, request=request)
        return Response(ClientSerializer(client).data, status=201)


class ClientDetailView(APIView):
    def get_permissions(self):
        return [IsAuthenticated()] if self.request.method == "GET" else [HasRole("ADMIN", "COMMERCIAL")()]

    def get(self, request, client_id):
        return Response(ClientDetailSerializer(get_object_or_404(Client, pk=client_id)).data)

    def patch(self, request, client_id):
        serializer = ClientUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        client = update_client(client_id, serializer.validated_data, request=request)
        return Response(ClientDetailSerializer(client).data)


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
        client = update_client(client_id, serializer.validated_data, request=request)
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
