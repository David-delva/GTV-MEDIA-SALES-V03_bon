"""Partage d'accès entre commerciaux (délégation).

    GET    /api/delegations              accès que j'ai donnés et reçus (en cours)
    GET    /api/delegations/colleagues   collègues auxquels je peux déléguer
    POST   /api/delegations              { delegateId, durationHours, canWrite, password }
    DELETE /api/delegations/:id          révoque (le commercial qui a donné l'accès, ou celui qui l'a reçu)

Sécurité : le mot de passe de l'utilisateur est redemandé pour accorder un accès ; durée limitée (7 jours
au plus) ; lecture seule par défaut ; jamais d'accès à l'administration ni au portail ; chaque octroi et
chaque révocation est journalisé, et les actions du collègue restent faites sous son propre compte.
"""

from datetime import timedelta

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from core.audit import write_audit
from core.drf.permissions import HasRole
from core.errors import AppError

from .models import AccessDelegation, Role, User, active_delegations

COMMERCIAL = HasRole("COMMERCIAL")  # seuls les commerciaux partagent : ADMIN et DG voient déjà tout
MAX_HOURS = 7 * 24


class DelegationCreateSerializer(serializers.Serializer):
    delegate_id = serializers.UUIDField()
    duration_hours = serializers.IntegerField(min_value=1, max_value=MAX_HOURS, default=24)
    can_write = serializers.BooleanField(default=False)
    password = serializers.CharField(max_length=128, trim_whitespace=False)


def _present(row: AccessDelegation) -> dict:
    return {
        "id": row.id,
        "grantor_name": row.grantor.name,
        "delegate_name": row.delegate.name,
        "can_write": row.can_write,
        "created_at": row.created_at,
        "expires_at": row.expires_at,
    }


class DelegationListView(APIView):
    permission_classes = [COMMERCIAL]

    def get(self, request):
        rows = active_delegations().select_related("grantor", "delegate")
        return Response(
            {
                "given": [
                    _present(r) for r in rows.filter(grantor=request.user).order_by("expires_at")
                ],
                "received": [
                    _present(r) for r in rows.filter(delegate=request.user).order_by("expires_at")
                ],
            }
        )

    def post(self, request):
        serializer = DelegationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = request.user
        if not user.check_password(data["password"]):
            raise AppError(403, "INVALID_PASSWORD", "Mot de passe incorrect.")
        with transaction.atomic():
            delegate = get_object_or_404(
                User, pk=data["delegate_id"], role=Role.COMMERCIAL, is_active=True
            )
            if delegate.pk == user.pk:
                raise AppError(
                    400, "VALIDATION_ERROR", "Vous ne pouvez pas vous donner accès à vous-même."
                )
            # un seul accès en cours par collègue : le nouveau remplace l'ancien
            AccessDelegation.objects.filter(
                grantor=user, delegate=delegate, revoked_at__isnull=True
            ).update(revoked_at=timezone.now())
            row = AccessDelegation.objects.create(
                grantor=user,
                delegate=delegate,
                can_write=data["can_write"],
                expires_at=timezone.now() + timedelta(hours=data["duration_hours"]),
            )
            write_audit(
                "DELEGATION_GRANTED",
                entity="user",
                entity_id=user.id,
                user=user,
                request=request,
                after={
                    "delegate": delegate.email,
                    "can_write": row.can_write,
                    "expires_at": row.expires_at.isoformat(),
                },
            )
        return Response(_present(row), status=201)


class DelegationColleaguesView(APIView):
    permission_classes = [COMMERCIAL]

    def get(self, request):
        rows = (
            User.objects.filter(role=Role.COMMERCIAL, is_active=True)
            .exclude(pk=request.user.pk)
            .order_by("name")
        )
        return Response([{"id": u.id, "name": u.name} for u in rows])


class DelegationDetailView(APIView):
    permission_classes = [COMMERCIAL]

    def delete(self, request, delegation_id):
        with transaction.atomic():
            row = get_object_or_404(
                active_delegations()
                .select_for_update(of=("self",))
                .filter(pk=delegation_id)
                .filter(models_q(request.user))
            )
            row.revoked_at = timezone.now()
            row.save(update_fields=["revoked_at"])
            write_audit(
                "DELEGATION_REVOKED",
                entity="user",
                entity_id=row.grantor_id,
                user=request.user,
                request=request,
                before={"delegate_id": str(row.delegate_id)},
            )
        return Response(status=204)


def models_q(user):
    from django.db.models import Q

    return Q(grantor=user) | Q(delegate=user)
