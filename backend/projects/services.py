# backend/projects/services.py
"""Règles métier des projets (partie K) : visibilité, droits d'écriture, transitions, soumission."""

from django.db import transaction
from django.db.models import QuerySet
from django.shortcuts import get_object_or_404

from accounts.models import Role
from core.audit import write_audit
from core.errors import AppError

from .models import Project

S = Project.Status

# K4 — matrice des transitions autorisées par PATCH /projects/:id/status.
# DRAFT -> SUBMITTED n'est PAS ici : il passe uniquement par ``POST /submit``, qui fige le
# ``scoring_snapshot``. Un projet clos est définitif.
ALLOWED_TRANSITIONS: dict[str, tuple[str, ...]] = {
    S.DRAFT: (),
    S.SUBMITTED: (S.NEGOTIATION, S.CLOSED_WON, S.CLOSED_LOST),
    S.NEGOTIATION: (S.CLOSED_WON, S.CLOSED_LOST),
    S.CLOSED_WON: (),
    S.CLOSED_LOST: (),
}


def visible_projects(user) -> QuerySet[Project]:
    """K2 — ADMIN et VIEWER (lecture seule) voient tous les projets ; un COMMERCIAL ne voit que
    les siens. Un projet hors périmètre est INTROUVABLE (404), pas « interdit » : on ne révèle
    pas son existence."""
    qs = Project.objects.select_related("client", "owner")
    if user.role == Role.COMMERCIAL:
        qs = qs.filter(owner=user)
    return qs


def get_visible_project(user, project_id, *, for_update: bool = False) -> Project:
    qs = visible_projects(user)
    if for_update:
        qs = qs.select_for_update(of=("self",))
    return get_object_or_404(qs, pk=project_id)


def ensure_can_write(user, project: Project) -> None:
    """ADMIN : tout. COMMERCIAL : ses projets (déjà garanti par la visibilité). VIEWER : rien."""
    if user.role == Role.ADMIN or (user.role == Role.COMMERCIAL and project.owner_id == user.id):
        return
    raise AppError(403, "FORBIDDEN", "Accès refusé")


def change_status(project_id, new_status: str, *, user, request) -> Project:
    with transaction.atomic():
        project = get_visible_project(user, project_id, for_update=True)
        ensure_can_write(user, project)
        if new_status not in ALLOWED_TRANSITIONS[project.status]:
            raise AppError(
                409,
                "INVALID_TRANSITION",
                f"Transition {project.status} → {new_status} non autorisée.",
            )
        before = project.status
        project.status = new_status
        project.save(update_fields=["status", "updated_at"])
        write_audit(
            "PROJECT_STATUS_CHANGED",
            entity="project",
            entity_id=project.id,
            user=user,
            request=request,
            before={"status": before},
            after={"status": new_status},
        )
    return project


def submit_project(project_id, scoring_snapshot: dict, *, user, request) -> Project:
    """K5 — fige ``scoring_snapshot`` et passe DRAFT -> SUBMITTED, en une seule opération."""
    with transaction.atomic():
        project = get_visible_project(user, project_id, for_update=True)
        ensure_can_write(user, project)
        if project.status != S.DRAFT:
            raise AppError(
                409, "INVALID_TRANSITION", "Seul un projet en brouillon peut être soumis."
            )
        project.scoring_snapshot = scoring_snapshot
        project.status = S.SUBMITTED
        project.save(update_fields=["scoring_snapshot", "status", "updated_at"])
        write_audit(
            "PROJECT_SUBMITTED",
            entity="project",
            entity_id=project.id,
            user=user,
            request=request,
            before={"status": S.DRAFT},
            after={"status": S.SUBMITTED},
        )
    return project
