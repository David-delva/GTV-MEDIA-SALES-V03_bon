"""Côté GTV : le compte de l'espace client d'une entreprise.

Une entreprise = un compte ; une adresse e-mail = un compte = une entreprise. La liste renvoie le
compte en cours (au plus un) suivi des accès retirés, pour l'historique.

    GET    /api/clients/:id/portal-users                    compte, statut, dernière connexion
    POST   /api/clients/:id/portal-users        {email, fullName}  ouvre le compte (ADMIN, COMMERCIAL) ;
                                                            409 CLIENT_HAS_ACCOUNT / EMAIL_USED_ELSEWHERE
    DELETE /api/clients/:id/portal-users/:uid               retire l'accès à cette entreprise
    POST   /api/clients/:id/portal-users/:uid/resend        renvoie l'invitation (compte non activé)
    DELETE /api/clients/:id/portal-users/:uid/sessions      déconnecte la personne partout
"""

from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from core.drf.permissions import HasRole
from crm.models import Client

from . import accounts
from .models import PortalMembership

STAFF = HasRole("ADMIN", "COMMERCIAL")
READERS = HasRole("ADMIN", "COMMERCIAL", "DG")


class InviteSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=150)
    full_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")


def _membership(client_id, user_id) -> PortalMembership:
    return get_object_or_404(
        PortalMembership.objects.select_related("user", "client"),
        client_id=client_id,
        user_id=user_id,
    )


class ClientPortalUsersView(APIView):
    def get_permissions(self):
        return [READERS()] if self.request.method == "GET" else [STAFF()]

    def get(self, request, client_id):
        return Response(accounts.members(get_object_or_404(Client, pk=client_id)))

    def post(self, request, client_id):
        client = get_object_or_404(Client, pk=client_id, is_active=True)
        serializer = InviteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        accounts.invite(
            client, data["email"], data["full_name"], staff=request.user, request=request
        )
        return Response(accounts.members(client), status=201)


class ClientPortalUserView(APIView):
    permission_classes = [STAFF]

    def delete(self, request, client_id, user_id):
        client = get_object_or_404(Client, pk=client_id)
        accounts.revoke_member(client, user_id, staff=request.user, request=request)
        return Response(status=204)


class ClientPortalUserResendView(APIView):
    permission_classes = [STAFF]

    def post(self, request, client_id, user_id):
        membership = _membership(client_id, user_id)
        accounts.resend_invitation(membership.user, membership.client)
        return Response(status=202)


class ClientPortalUserSessionsView(APIView):
    permission_classes = [STAFF]

    def delete(self, request, client_id, user_id):
        membership = _membership(client_id, user_id)
        closed = accounts.revoke_sessions(membership.user)
        accounts.revoke_devices(membership.user)
        return Response({"closed": closed})
