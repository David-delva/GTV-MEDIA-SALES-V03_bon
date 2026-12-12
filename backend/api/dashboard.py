# backend/api/dashboard.py
"""``GET /api/admin/dashboard`` (K8) — indicateurs de l'espace d'administration (ADMIN)."""

import uuid

from django.db.models import Count
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role, User
from core.drf.permissions import HasRole
from pricing.models import RateCard
from projects.models import Project
from quotes.models import QuoteRequest

from .sales_dashboard import build_dashboard

CLOSED_REQUEST_STATUSES = (
    QuoteRequest.Status.ACCEPTE,
    QuoteRequest.Status.REFUSE,
    QuoteRequest.Status.EXPIRE,
    QuoteRequest.Status.CLOS,
)


def _by(queryset, field: str, choices) -> dict[str, int]:
    """Comptage par valeur, avec toutes les valeurs possibles présentes (0 si absentes)."""
    counts = dict(queryset.values_list(field).annotate(n=Count("pk")).order_by())
    return {value: counts.get(value, 0) for value, _ in choices}


class AdminDashboardView(APIView):
    permission_classes = [HasRole("ADMIN")]

    def get(self, request):
        cards_by_status = _by(RateCard.objects.all(), "status", RateCard.Status.choices)
        default_card = RateCard.objects.filter(is_default=True).first()
        users = User.objects.all()
        projects_by_status = _by(Project.objects.all(), "status", Project.Status.choices)
        requests = QuoteRequest.objects.filter(deleted_at__isnull=True)
        requests_by_status = _by(requests, "status", QuoteRequest.Status.choices)

        return Response(
            {
                "rate_cards": {
                    "total": sum(cards_by_status.values()),
                    "by_status": cards_by_status,
                    "default_id": default_card.id if default_card else None,
                    "default_name": default_card.name if default_card else None,
                },
                "users": {
                    "total": users.count(),
                    "active": users.filter(is_active=True).count(),
                    "by_role": _by(users, "role", Role.choices),
                },
                "projects": {
                    "total": sum(projects_by_status.values()),
                    "open": sum(
                        n
                        for s, n in projects_by_status.items()
                        if s not in (Project.Status.CLOSED_WON, Project.Status.CLOSED_LOST)
                    ),
                    "by_status": projects_by_status,
                },
                "visitor_requests": {
                    "total": sum(requests_by_status.values()),
                    "open": sum(
                        n for s, n in requests_by_status.items() if s not in CLOSED_REQUEST_STATUSES
                    ),
                    "by_status": requests_by_status,
                },
            }
        )


class SalesDashboardView(APIView):
    """``GET /api/dashboard?period=12m&ownerId=`` (R7) : voir ``api/sales_dashboard.py``."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        owner_id = None
        raw = request.query_params.get("ownerId")
        if raw:
            try:
                owner_id = uuid.UUID(raw)
            except ValueError:
                owner_id = None
        period = request.query_params.get("period") or "12m"
        group = request.query_params.get("group") or "month"
        return Response(
            build_dashboard(request.user, period=period, owner_id=owner_id, group=group)
        )
