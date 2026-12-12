# backend/projects/services.py
"""Règles métier des projets (partie K) : visibilité, droits d'écriture, transitions, soumission,
modification d'un brouillon et simulations sauvegardées."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.db import transaction
from django.db.models import QuerySet
from django.shortcuts import get_object_or_404

from accounts.models import Role, accessible_owner_ids
from core import settings_store
from core.audit import write_audit
from core.errors import AppError
from core.models import Setting
from pricing.models import RateCardLine
from scoring.models import ScoringWeightSet

from .models import Project, Simulation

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
    """K2 — ADMIN et DG (lecture seule) voient tous les projets ; un COMMERCIAL ne voit que
    les siens. Un projet hors périmètre est INTROUVABLE (404), pas « interdit » : on ne révèle
    pas son existence."""
    qs = Project.objects.select_related("client", "owner")
    if user.role == Role.COMMERCIAL:
        qs = qs.filter(owner_id__in=accessible_owner_ids(user))
    return qs


def get_visible_project(user, project_id, *, for_update: bool = False) -> Project:
    qs = visible_projects(user)
    if for_update:
        qs = qs.select_for_update(of=("self",))
    return get_object_or_404(qs, pk=project_id)


def ensure_can_write(user, project: Project) -> None:
    """ADMIN : tout. COMMERCIAL : ses projets (déjà garanti par la visibilité). DG : rien."""
    if user.role == Role.ADMIN or (
        user.role == Role.COMMERCIAL and project.owner_id in accessible_owner_ids(user, write=True)
    ):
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


def update_project(project_id, data: dict, *, user, request) -> Project:
    """Modifie un projet en BROUILLON (titre, client, dates, budget). Un projet soumis est figé."""
    with transaction.atomic():
        project = get_visible_project(user, project_id, for_update=True)
        ensure_can_write(user, project)
        if project.status != S.DRAFT:
            raise AppError(409, "PROJECT_LOCKED", "Seul un projet en brouillon peut être modifié.")
        if "client" in data and settings_store.forbidden_sector(data["client"].sector):
            raise AppError(400, "FORBIDDEN_SECTOR", "Ce secteur d'activité n'est pas accepté.")
        start = data.get("campaign_start", project.campaign_start)
        end = data.get("campaign_end", project.campaign_end)
        if start and end and end < start:
            raise AppError(
                400,
                "VALIDATION_ERROR",
                "campaignEnd : la fin de campagne ne peut pas précéder son début.",
            )
        before = {k: _jsonable(getattr(project, k)) for k in data}
        for field, value in data.items():
            setattr(project, field, value)
        project.save()
        write_audit(
            "PROJECT_UPDATED",
            entity="project",
            entity_id=project.id,
            user=user,
            request=request,
            before=before,
            after={k: _jsonable(getattr(project, k)) for k in data},
        )
    return project


def _jsonable(value):
    """Valeur de champ -> JSON pour le journal d'audit (dates, Decimal, client)."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if hasattr(value, "pk"):
        return str(value.pk)
    return str(value)


# ── Simulations sauvegardées (D6) ────────────────────────────────────────────

_CENT = Decimal("0.01")
_HUNDRED = Decimal(100)


def _tva_rate() -> Decimal:
    """Taux de TVA (%) lu dans ``core.Setting`` (``tva_rate``) ; 0 si absent ou invalide."""
    row = Setting.objects.filter(pk="tva_rate").first()
    try:
        rate = Decimal(str(row.value)) if row is not None else Decimal(0)
    except InvalidOperation, TypeError, ValueError:
        return Decimal(0)
    return rate if Decimal(0) <= rate <= _HUNDRED else Decimal(0)


def _rate_lines_by_key(rate_card) -> dict[tuple, RateCardLine]:
    """Ligne retenue par (format, tranche, canal) : même règle déterministe que le scoring."""
    lines: dict[tuple, RateCardLine] = {}
    ordered = sorted(
        rate_card.lines.select_related("format"),
        key=lambda ln: (ln.support_id is not None, ln.duration_s or 0, str(ln.id)),
    )
    for line in ordered:
        lines.setdefault((str(line.format_id), line.daypart, line.channel), line)
    return lines


def _money(value: Decimal) -> Decimal:
    return value.quantize(_CENT, ROUND_HALF_UP)


def save_simulation(project_id, data: dict, *, user, request) -> Simulation:
    """Enregistre l'état du simulateur d'un projet en BROUILLON.

    Les PRIX, libellés et plafonds de remise sont relus dans la grille du projet : le navigateur
    n'envoie que des choix (option, quantité, remise, verrou). Une option absente de la grille ou
    une remise au-delà du plafond est refusée. Les totaux sont recalculés en ``Decimal``.
    """
    with transaction.atomic():
        project = get_visible_project(user, project_id, for_update=True)
        ensure_can_write(user, project)
        if project.status != S.DRAFT:
            raise AppError(
                409, "PROJECT_LOCKED", "Seul un projet en brouillon peut être enregistré."
            )

        rate_lines = _rate_lines_by_key(project.rate_card)
        out_lines: list[dict] = []
        total_gross = Decimal(0)
        total_net = Decimal(0)
        for item in data["lines"]:
            line = rate_lines.get((str(item["format_id"]), item["daypart"], item["channel"]))
            if line is None:
                raise AppError(
                    400,
                    "INVALID_SELECTION",
                    "Une ligne du plan ne figure pas dans la grille tarifaire du projet.",
                )
            discount = item["discount_pct"]
            if discount > line.discount_max_pct:
                raise AppError(
                    400,
                    "DISCOUNT_EXCEEDED",
                    f"Remise de {discount} % supérieure au plafond de {line.discount_max_pct} % "
                    f"pour {line.format.label}.",
                )
            gross = _money(line.gross_price * item["quantity"])
            net = _money(gross * (_HUNDRED - discount) / _HUNDRED)
            total_gross += gross
            total_net += net
            out_lines.append(
                {
                    "format_id": str(line.format_id),
                    "format_label": line.format.label,
                    "daypart": line.daypart,
                    "channel": line.channel,
                    "gross_price_unit": float(line.gross_price),
                    "quantity": item["quantity"],
                    "discount_pct": float(discount),
                    "discount_max_pct": float(line.discount_max_pct),
                    "is_locked": item["is_locked"],
                    "scoring": item.get("scoring"),
                    "gross_total": float(gross),
                    "net_total": float(net),
                }
            )

        tva = _tva_rate()
        budget = project.budget_target
        simulation = Simulation.objects.create(
            project=project,
            label=(data.get("label") or "").strip() or None,
            inputs={
                "lines": [
                    {
                        "format_id": str(i["format_id"]),
                        "daypart": i["daypart"],
                        "channel": i["channel"],
                        "quantity": i["quantity"],
                        "discount_pct": str(i["discount_pct"]),
                        "is_locked": i["is_locked"],
                    }
                    for i in data["lines"]
                ],
                "budget_target": None if budget is None else str(budget),
            },
            outputs={
                "lines": out_lines,
                "total_gross": float(total_gross),
                "total_net": float(total_net),
                "tva_rate": float(tva),
                "budget_usage_pct": float(_money(total_net / budget * _HUNDRED))
                if budget
                else None,
            },
            total_ht=total_net,
            total_ttc=_money(total_net * (_HUNDRED + tva) / _HUNDRED),
            rate_card=project.rate_card,
            weight_set=ScoringWeightSet.objects.filter(is_active=True).first(),
        )
        project.save(update_fields=["updated_at"])  # le projet remonte dans les listes
        write_audit(
            "SIMULATION_SAVED",
            entity="project",
            entity_id=project.id,
            user=user,
            request=request,
            after={
                "simulation_id": str(simulation.id),
                "lines": len(out_lines),
                "total_ht": str(total_net),
            },
        )
    return simulation
