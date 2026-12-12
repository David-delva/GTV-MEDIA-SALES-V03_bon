# backend/accounts/admin_views.py
"""Gestion des comptes par un ADMIN (K7).

    GET   /api/admin/users              liste
    POST  /api/admin/users              crée un compte
    PATCH /api/admin/users/:id          nom, rôle, réinitialisation du mot de passe
    PATCH /api/admin/users/:id/active   active / désactive

Le mot de passe n'est jamais renvoyé ni journalisé. Désactiver un compte invalide ses sessions
(comportement natif de Django) ; désactiver ou rétrograder le DERNIER ADMIN actif est refusé
(409 ``LAST_ADMIN``, garde portée par ``User.save``).
"""

from django.db import IntegrityError, transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from core.audit import write_audit
from core.drf.permissions import HasRole
from core.errors import AppError
from crm.assignment import MANAGER_ROLES, managed_client_count

from .admin_serializers import (
    AdminUserCreateSerializer,
    AdminUserSerializer,
    AdminUserUpdateSerializer,
)
from .models import User


def _email_taken() -> AppError:
    return AppError(409, "EMAIL_ALREADY_USED", "Un compte existe déjà avec cette adresse e-mail.")


def _ensure_no_clients(user, action: str) -> None:
    """Un responsable de clients ne peut pas quitter le portefeuille sans réaffectation."""
    count = managed_client_count(user)
    if count:
        raise AppError(
            409,
            "USER_HAS_CLIENTS",
            f"{user.name} est responsable de {count} client(s) : réaffectez-les avant de {action}.",
        )


class AdminUserListCreateView(APIView):
    permission_classes = [HasRole("ADMIN")]

    def get(self, request):
        users = User.objects.annotate(managed_client_count=Count("managed_clients")).order_by(
            "name", "email"
        )
        return Response(AdminUserSerializer(users, many=True).data)

    def post(self, request):
        serializer = AdminUserCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if User.objects.filter(email__iexact=data["email"]).exists():
            raise _email_taken()
        try:
            with transaction.atomic():
                user = User.objects.create_user(
                    email=data["email"],
                    password=data["password"],
                    name=data["name"],
                    role=data["role"],
                )
                write_audit(
                    "USER_CREATED",
                    entity="user",
                    entity_id=user.id,
                    user=request.user,
                    request=request,
                    after={"email": user.email, "role": user.role},  # jamais le mot de passe
                )
        except IntegrityError:  # deux créations simultanées avec la même adresse
            raise _email_taken() from None
        return Response(AdminUserSerializer(user).data, status=201)


class AdminUserDetailView(APIView):
    permission_classes = [HasRole("ADMIN")]

    def patch(self, request, user_id):
        with transaction.atomic():
            user = get_object_or_404(User.objects.select_for_update(), pk=user_id)
            serializer = AdminUserUpdateSerializer(data=request.data, context={"user": user})
            serializer.is_valid(raise_exception=True)
            data = serializer.validated_data
            before = {"name": user.name, "role": user.role}
            fields = []
            if "name" in data:
                new_name = data["name"].strip()
                if new_name != user.name:
                    user.name = new_name
                    fields.append("name")
            if "role" in data and data["role"] != user.role:
                if data["role"] not in MANAGER_ROLES:
                    _ensure_no_clients(user, "changer ce rôle")
                user.role = data["role"]
                fields.append("role")
            if "password" in data:  # invalide les sessions ouvertes de ce compte
                user.set_password(data["password"])
                fields.append("password")
            if not fields:
                return Response(AdminUserSerializer(user).data)
            user.save(update_fields=fields)  # LastAdminError (409) si dernier ADMIN rétrogradé
            write_audit(
                "USER_UPDATED",
                entity="user",
                entity_id=user.id,
                user=request.user,
                request=request,
                before=before,
                after={
                    "name": user.name,
                    "role": user.role,
                    "password_reset": "password" in data,  # jamais le mot de passe lui-même
                },
            )
        return Response(AdminUserSerializer(user).data)


class AdminUserActiveView(APIView):
    permission_classes = [HasRole("ADMIN")]

    def patch(self, request, user_id):
        flag = request.data.get("is_active") if hasattr(request.data, "get") else None
        if not isinstance(flag, bool):
            raise AppError(400, "VALIDATION_ERROR", "isActive : un booléen est attendu")
        with transaction.atomic():
            user = get_object_or_404(User.objects.select_for_update(), pk=user_id)
            if user.is_active != flag:
                if not flag:
                    _ensure_no_clients(user, "désactiver ce compte")
                user.is_active = flag
                user.save(
                    update_fields=["is_active"]
                )  # LastAdminError (409) si dernier ADMIN actif
                write_audit(
                    "USER_ACTIVATED" if flag else "USER_DEACTIVATED",
                    entity="user",
                    entity_id=user.id,
                    user=request.user,
                    request=request,
                    before={"is_active": not flag},
                    after={"is_active": flag},
                )
        return Response({"id": user.id, "is_active": user.is_active})
