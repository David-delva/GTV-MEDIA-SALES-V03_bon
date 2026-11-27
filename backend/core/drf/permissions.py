# backend/core/drf/permissions.py
"""Permissions par rôle (tâche H10).

    class RateCardAdminView(APIView):
        permission_classes = [HasRole("ADMIN")]

    permission_classes = [HasRole("ADMIN", "COMMERCIAL")]   # l'un OU l'autre

Un visiteur non connecté reçoit 401 ``UNAUTHENTICATED`` ; un utilisateur connecté mais
sans le bon rôle reçoit 403 ``FORBIDDEN``.
"""

from rest_framework.permissions import BasePermission


def HasRole(*roles: str) -> type[BasePermission]:  # noqa: N802 (fabrique de classe)
    from accounts.models import Role  # import tardif : évite un import circulaire au chargement

    unknown = set(roles) - set(Role.values)
    if not roles or unknown:
        raise ValueError(f"Rôle(s) invalide(s) : {sorted(unknown) or 'aucun rôle donné'}")
    allowed = frozenset(roles)

    class _HasRole(BasePermission):
        message = "Accès refusé : droits insuffisants."

        def has_permission(self, request, view):
            user = request.user
            return bool(user and user.is_authenticated and user.is_active and user.role in allowed)

    _HasRole.__name__ = "HasRole_" + "_".join(sorted(allowed))
    return _HasRole
