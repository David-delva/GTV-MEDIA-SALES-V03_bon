# backend/projects/views.py
"""Projets et relances (K2 à K6, K10).

    GET    /api/projects                              liste (filtres : status, clientId, ownerId, q)
    GET    /api/projects/:id
    PATCH  /api/projects/:id                          ADMIN, COMMERCIAL (propriétaire), brouillon
    POST   /api/projects                              ADMIN, COMMERCIAL
    PATCH  /api/projects/:id/status                   ADMIN, COMMERCIAL (propriétaire)
    POST   /api/projects/:id/submit                   fige scoring_snapshot, statut SUBMITTED
    GET    /api/projects/:id/follow-ups               tous rôles (projet visible)
    POST   /api/projects/:id/follow-ups               ADMIN, COMMERCIAL (propriétaire)
    PATCH  /api/projects/:id/follow-ups/:followUpId
    DELETE /api/projects/:id/follow-ups/:followUpId
    GET    /api/projects/:id/simulations              simulations sauvegardées (récentes en tête)
    POST   /api/projects/:id/simulations              ADMIN, COMMERCIAL (propriétaire), brouillon

Visibilité : voir ``projects.services.visible_projects``.
"""

from django.db import transaction
from django.db.models import F, Prefetch, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core import settings_store
from core.audit import write_audit
from core.drf.permissions import HasRole
from core.errors import AppError
from core.models import TrashItem
from core.references import next_reference
from core.trash import move_to_trash
from crm.assignment import auto_assign, notify_foreign_project
from pricing.services import get_default_rate_card
from quotes.models import Quote

from .models import Project, ProjectFollowUp
from .serializers import (
    FollowUpCreateSerializer,
    FollowUpSerializer,
    FollowUpUpdateSerializer,
    ProjectCreateSerializer,
    ProjectListQuerySerializer,
    ProjectSerializer,
    ProjectStatusSerializer,
    ProjectSubmitSerializer,
    ProjectUpdateSerializer,
    SimulationCreateSerializer,
    SimulationSerializer,
)
from .services import (
    change_status,
    ensure_can_write,
    get_visible_project,
    save_simulation,
    submit_project,
    update_project,
    visible_projects,
)

WRITERS = HasRole("ADMIN", "COMMERCIAL")


class ProjectListCreateView(APIView):
    def get_permissions(self):
        return [IsAuthenticated()] if self.request.method == "GET" else [WRITERS()]

    def get(self, request):
        query = ProjectListQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data
        qs = visible_projects(request.user).order_by("-created_at")
        if "status" in params:
            qs = qs.filter(status=params["status"])
        if "clientId" in params:
            qs = qs.filter(client_id=params["clientId"])
        if "ownerId" in params:  # sans effet de plus pour un COMMERCIAL : déjà limité aux siens
            qs = qs.filter(owner_id=params["ownerId"])
        if params.get("q"):
            qs = qs.filter(Q(title__icontains=params["q"]) | Q(reference__icontains=params["q"]))
        qs = qs.prefetch_related(
            Prefetch(
                "quotes",
                queryset=Quote.objects.filter(status="ACCEPTED").prefetch_related("invoices"),
            )
        )
        return Response(ProjectSerializer(qs, many=True).data)

    def post(self, request):
        serializer = ProjectCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if settings_store.forbidden_sector(serializer.validated_data["client"].sector):
            raise AppError(400, "FORBIDDEN_SECTOR", "Ce secteur d'activité n'est pas accepté.")
        rate_card = get_default_rate_card()  # 404 NO_ACTIVE_RATE_CARD si aucune grille active
        with transaction.atomic():
            project = Project.objects.create(
                reference=next_reference(Project, "PRJ"),
                owner=request.user,
                rate_card=rate_card,
                **serializer.validated_data,
            )
            write_audit(
                "PROJECT_CREATED",
                entity="project",
                entity_id=project.id,
                user=request.user,
                request=request,
                after={"reference": project.reference, "title": project.title},
            )
            auto_assign(project.client, request.user, request=request)
            notify_foreign_project(project)
        return Response({"id": project.id}, status=201)


class ProjectDetailView(APIView):
    def get_permissions(self):
        return [IsAuthenticated()] if self.request.method == "GET" else [WRITERS()]

    def _get(self, user, project_id):
        project = get_visible_project(user, project_id)
        return (
            visible_projects(user)
            .prefetch_related(
                Prefetch(
                    "quotes",
                    queryset=Quote.objects.filter(status="ACCEPTED").prefetch_related("invoices"),
                )
            )
            .get(pk=project.pk)
        )

    def get(self, request, project_id):
        return Response(ProjectSerializer(self._get(request.user, project_id)).data)

    def patch(self, request, project_id):
        serializer = ProjectUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        project = update_project(
            project_id, serializer.validated_data, user=request.user, request=request
        )
        project = self._get(request.user, project.id)  # client/owner/order à jour
        return Response(ProjectSerializer(project).data)


class SimulationListCreateView(APIView):
    def get_permissions(self):
        return [IsAuthenticated()] if self.request.method == "GET" else [WRITERS()]

    def get(self, request, project_id):
        project = get_visible_project(request.user, project_id)
        simulations = project.simulations.order_by("-created_at")[:20]
        return Response(SimulationSerializer(simulations, many=True).data)

    def post(self, request, project_id):
        serializer = SimulationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        simulation = save_simulation(
            project_id, serializer.validated_data, user=request.user, request=request
        )
        return Response(SimulationSerializer(simulation).data, status=201)


class ProjectStatusView(APIView):
    permission_classes = [WRITERS]

    def patch(self, request, project_id):
        serializer = ProjectStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        project = change_status(
            project_id, serializer.validated_data["status"], user=request.user, request=request
        )
        return Response({"id": project.id, "status": project.status})


class ProjectSubmitView(APIView):
    permission_classes = [WRITERS]

    def post(self, request, project_id):
        serializer = ProjectSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        project = submit_project(
            project_id,
            serializer.validated_data["scoring_snapshot"],
            user=request.user,
            request=request,
        )
        return Response({"id": project.id, "status": project.status})


class FollowUpListCreateView(APIView):
    def get_permissions(self):
        return [IsAuthenticated()] if self.request.method == "GET" else [WRITERS()]

    def get(self, request, project_id):
        project = get_visible_project(request.user, project_id)
        follow_ups = (
            project.follow_ups.select_related("author")
            # relances ouvertes d'abord (échéance la plus proche en tête), puis les terminées
            .order_by(F("completed_at").asc(nulls_first=True), "due_date", "created_at")
        )
        return Response(FollowUpSerializer(follow_ups, many=True).data)

    def post(self, request, project_id):
        serializer = FollowUpCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        project = get_visible_project(request.user, project_id)
        ensure_can_write(request.user, project)
        follow_up = ProjectFollowUp.objects.create(
            project=project, author=request.user, **serializer.validated_data
        )
        return Response(FollowUpSerializer(follow_up).data, status=201)


class FollowUpDetailView(APIView):
    permission_classes = [WRITERS]

    def _get(self, request, project_id, follow_up_id):
        project = get_visible_project(request.user, project_id)
        ensure_can_write(request.user, project)
        return get_object_or_404(
            ProjectFollowUp.objects.select_related("author"), pk=follow_up_id, project=project
        )

    def patch(self, request, project_id, follow_up_id):
        serializer = FollowUpUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        follow_up = self._get(request, project_id, follow_up_id)
        data = serializer.validated_data
        if "note" in data:
            follow_up.note = data["note"]
        if "due_date" in data:
            follow_up.due_date = data["due_date"]
        if "completed" in data:
            if data["completed"]:
                follow_up.completed_at = follow_up.completed_at or timezone.now()
            else:
                follow_up.completed_at = None
        follow_up.save()
        return Response(FollowUpSerializer(follow_up).data)

    def delete(self, request, project_id, follow_up_id):
        follow_up = self._get(request, project_id, follow_up_id)
        label = f"{follow_up.note[:120]} — projet {follow_up.project.reference}"
        move_to_trash([follow_up], kind=TrashItem.Kind.FOLLOW_UP, label=label, user=request.user)
        return Response(status=204)
