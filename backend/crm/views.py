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

Portefeuille (commercial responsable, voir ``crm.assignment``) :
    GET   /api/clients?manager=me|none|<id>  filtre sur le responsable (aussi sur /api/admin/clients)
    GET   /api/clients/account-managers      responsables possibles + taille du portefeuille
    POST  /api/clients/:id/assign            attribue / retire le responsable (ADMIN)
    POST  /api/clients/:id/claim             prise en charge d'un client sans responsable (COMMERCIAL)
    GET   /api/clients/:id/assignments       historique des responsables
    POST  /api/admin/clients/reassign        réaffectation groupée d'un commercial à un autre (ADMIN)
"""

import uuid

from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.db.models.functions import Lower
from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User, accessible_owner_ids
from core import settings_store
from core.audit import write_audit
from core.drf.permissions import HasRole
from core.errors import AppError

from .assignment import MANAGER_ROLES, assign_client, auto_assign, bulk_reassign, claim_client
from .models import Advertiser, Client, Contact
from .serializers import (
    BILLING_FIELDS,
    ActiveFlagSerializer,
    AdminClientSerializer,
    AssignClientSerializer,
    ClientAssignmentSerializer,
    ClientContactCreateSerializer,
    ClientContactSerializer,
    ClientCreateSerializer,
    ClientDetailSerializer,
    ClientSerializer,
    ClientUpdateSerializer,
    ReassignClientsSerializer,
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
    sector = _clean(data.get("sector") or "")
    if settings_store.forbidden_sector(sector):
        raise AppError(400, "FORBIDDEN_SECTOR", "Ce secteur d'activité n'est pas accepté.")
    if _name_taken(name):
        raise AppError(409, "CLIENT_ALREADY_EXISTS", "Un client porte déjà ce nom.")
    with transaction.atomic():
        extra = {f: _clean(data[f]) for f in BILLING_FIELDS if f in data}
        if not extra.get("country"):
            extra.pop("country", None)
        try:
            with transaction.atomic():
                client = Client.objects.create(name=name, sector=sector, **extra)
        except IntegrityError:
            raise AppError(409, "CLIENT_ALREADY_EXISTS", "Un client porte déjà ce nom.") from None
        write_audit(
            "CLIENT_CREATED",
            entity="client",
            entity_id=client.id,
            user=request.user,
            request=request,
            after={"name": client.name, "sector": client.sector},
        )
        auto_assign(client, request.user, request=request)
    return client


def update_client(
    client_id, data: dict, *, request, user=None, action: str = "CLIENT_UPDATED"
) -> Client:
    """Modifie une fiche (verrouillée) : nom unique, champs vides -> NULL. ``user`` : auteur à
    journaliser (``None`` pour une modification faite par le client depuis son espace)."""
    with transaction.atomic():
        client = get_object_or_404(Client.objects.select_for_update(), pk=client_id)
        before = client_snapshot(client)
        if "sector" in data and settings_store.forbidden_sector(_clean(data["sector"] or "")):
            raise AppError(400, "FORBIDDEN_SECTOR", "Ce secteur d'activité n'est pas accepté.")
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
        try:
            with transaction.atomic():
                client.save()
        except IntegrityError:
            raise AppError(409, "CLIENT_ALREADY_EXISTS", "Un client porte déjà ce nom.") from None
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


def _filter_manager(qs, request):
    """``?manager=me`` (avec les portefeuilles délégués), ``none`` ou l'identifiant d'un commercial."""
    value = request.query_params.get("manager")
    if not value:
        return qs
    if value == "me":
        return qs.filter(account_manager_id__in=accessible_owner_ids(request.user))
    if value == "none":
        return qs.filter(account_manager__isnull=True)
    try:
        return qs.filter(account_manager_id=uuid.UUID(value))
    except ValueError:
        raise AppError(400, "VALIDATION_ERROR", "manager : me, none ou un identifiant") from None


class ClientListView(APIView):
    def get_permissions(self):
        return (
            [IsAuthenticated()]
            if self.request.method == "GET"
            else [HasRole("ADMIN", "COMMERCIAL")()]
        )

    def get(self, request):
        active_clients = (
            Client.objects.filter(is_active=True).select_related("account_manager").order_by("name")
        )
        active_clients = _filter_manager(active_clients, request)
        if (
            request.query_params.get("details") == "1"
        ):  # tableau des clients : fiches actives complètes
            clients = active_clients.annotate(project_count=Count("projects"))
            return Response(AdminClientSerializer(clients, many=True).data)
        return Response(ClientSerializer(active_clients, many=True).data)

    def post(self, request):
        serializer = ClientCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        client = create_client(serializer.validated_data, request=request)
        return Response(ClientSerializer(client).data, status=201)


class ClientDetailView(APIView):
    def get_permissions(self):
        return (
            [IsAuthenticated()]
            if self.request.method == "GET"
            else [HasRole("ADMIN", "COMMERCIAL")()]
        )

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
        clients = (
            Client.objects.select_related("account_manager")
            .annotate(project_count=Count("projects"))
            .order_by("name")
        )
        return Response(AdminClientSerializer(_filter_manager(clients, request), many=True).data)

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


class ClientContactListCreateView(APIView):
    """Liste et ajoute les contacts rattachés à une fiche client (accès espace client)."""

    def get_permissions(self):
        return (
            [IsAuthenticated()]
            if self.request.method == "GET"
            else [HasRole("ADMIN", "COMMERCIAL")()]
        )

    def get(self, request, client_id):
        client = get_object_or_404(Client, pk=client_id)
        contacts = Contact.objects.filter(
            advertiser__client=client, deleted_at__isnull=True
        ).order_by("-created_at")
        return Response(ClientContactSerializer(contacts, many=True).data)

    def post(self, request, client_id):
        serializer = ClientContactCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        with transaction.atomic():
            client = get_object_or_404(Client.objects.select_for_update(), pk=client_id)
            if Contact.objects.filter(
                advertiser__client=client, deleted_at__isnull=True, email__iexact=data["email"]
            ).exists():
                raise AppError(
                    409, "CONTACT_ALREADY_EXISTS", "Un contact actif porte déjà cet e-mail."
                )
            adv = (
                Advertiser.objects.filter(client=client, deleted_at__isnull=True)
                .order_by("created_at")
                .first()
            )
            if adv is None:
                adv = Advertiser.objects.create(
                    company_name=client.name,
                    sector_code=client.sector,
                    city=client.city,
                    country=client.country or "Gabon",
                    tax_id=client.tax_id,
                    client=client,
                )
            contact = Contact.objects.create(
                advertiser=adv,
                full_name=data["full_name"].strip(),
                function=_clean(data.get("function") or ""),
                email=data["email"].strip().lower(),
                phone=_clean(data.get("phone") or ""),
            )
            write_audit(
                "PORTAL_CONTACT_ADDED",
                entity="client",
                entity_id=client.id,
                user=request.user,
                request=request,
                after={
                    "contact_id": str(contact.id),
                    "email": contact.email,
                    "full_name": contact.full_name,
                },
            )
        return Response(ClientContactSerializer(contact).data, status=201)


class ClientContactDetailView(APIView):
    """Révoque un contact portail rattaché à une fiche client (soft-delete)."""

    permission_classes = [HasRole("ADMIN", "COMMERCIAL")]

    def delete(self, request, client_id, contact_id):
        with transaction.atomic():
            client = get_object_or_404(Client, pk=client_id)
            contact = get_object_or_404(
                Contact.objects.select_for_update(),
                pk=contact_id,
                advertiser__client=client,
                deleted_at__isnull=True,
            )
            contact.soft_delete()
            write_audit(
                "PORTAL_CONTACT_REVOKED",
                entity="client",
                entity_id=client.id,
                user=request.user,
                request=request,
                before={
                    "contact_id": str(contact.id),
                    "email": contact.email,
                    "full_name": contact.full_name,
                },
            )
        return Response(status=204)


# ─── Portefeuille : commercial responsable ───────────────────────────────────


def _portfolio_stats(manager_id) -> dict:
    """Facturé TTC (avoirs déduits) de l'année civile et devis envoyés en attente du portefeuille."""
    from django.db.models import Sum
    from django.utils import timezone

    from billing.models import Invoice
    from quotes.models import Quote

    scope = (
        {"client__account_manager_id": manager_id}
        if manager_id
        else {"client__account_manager__isnull": True}
    )
    year = timezone.localdate().year
    # facture annulée + son avoir négatif s'annulent : on somme tout pour obtenir le net
    invoiced = (
        Invoice.objects.filter(**scope, issue_date__year=year).aggregate(total=Sum("total_ttc"))[
            "total"
        ]
        or 0
    )
    pending = Quote.objects.filter(**scope, status="SENT").aggregate(
        total=Sum("total_ttc"), count=Count("id")
    )
    return {
        "invoiced_year": float(invoiced),
        "pending_quotes": pending["count"] or 0,
        "pending_amount": float(pending["total"] or 0),
    }


def _manager(user_id):
    if user_id is None:
        return None
    return get_object_or_404(User, pk=user_id, is_active=True, role__in=MANAGER_ROLES)


class AccountManagerListView(APIView):
    """Commerciaux pouvant être responsables, avec la taille de leur portefeuille.

    ``?stats=1`` (ADMIN, DG) : ajoute le facturé TTC de l'année et les devis en attente du
    portefeuille, plus une ligne « sans responsable » (``id = null``)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        rows = (
            User.objects.filter(is_active=True, role__in=MANAGER_ROLES)
            .annotate(
                client_count=Count("managed_clients", filter=Q(managed_clients__is_active=True))
            )
            .order_by("name")
        )
        data = [
            {"id": str(u.id), "name": u.name, "role": u.role, "client_count": u.client_count}
            for u in rows
        ]
        if request.query_params.get("stats") == "1" and request.user.role in ("ADMIN", "DG"):
            data = [row for row in data if row["client_count"]]
            orphans = Client.objects.filter(is_active=True, account_manager__isnull=True).count()
            data.append(
                {"id": None, "name": "Sans responsable", "role": None, "client_count": orphans}
            )
            for row in data:
                row.update(_portfolio_stats(row["id"]))
        return Response(data)


class ClientAssignView(APIView):
    permission_classes = [HasRole("ADMIN")]

    def post(self, request, client_id):
        serializer = AssignClientSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        assign_client(
            client_id,
            _manager(data["user_id"]),
            by=request.user,
            reason=data["reason"],
            request=request,
        )
        client = Client.objects.select_related("account_manager").get(pk=client_id)
        return Response(ClientDetailSerializer(client).data)


class ClientClaimView(APIView):
    permission_classes = [HasRole("ADMIN", "COMMERCIAL")]

    def post(self, request, client_id):
        claim_client(client_id, user=request.user, request=request)
        client = Client.objects.select_related("account_manager").get(pk=client_id)
        return Response(ClientDetailSerializer(client).data)


class ClientAssignmentListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, client_id):
        client = get_object_or_404(Client, pk=client_id)
        rows = client.assignments.select_related("previous", "new", "assigned_by")[:50]
        return Response(ClientAssignmentSerializer(rows, many=True).data)


class AdminClientReassignView(APIView):
    permission_classes = [HasRole("ADMIN")]

    def post(self, request):
        serializer = ReassignClientsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        from_user = get_object_or_404(User, pk=data["from_user_id"])
        moved = bulk_reassign(
            from_user,
            _manager(data["to_user_id"]),
            by=request.user,
            client_ids=data.get("client_ids"),
            reason=data["reason"],
            request=request,
        )
        return Response({"moved": moved})
