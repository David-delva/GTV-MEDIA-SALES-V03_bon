"""Outils de test de l'espace client : comptes nominatifs et connexion."""

import re
from datetime import timedelta

from django.contrib.auth.hashers import make_password
from django.utils import timezone
from rest_framework.test import APIClient

from portal import accounts
from portal.models import PortalDevice, PortalMembership, PortalUser

PASSWORD = "Essai-Portail-2026!"  # valeur de test uniquement
OTP = re.compile(r"^\s+(\d{6})\s*$", re.M)
ACTIVATION = re.compile(r"/espace-client/activation/([\w-]+)")
RESET = re.compile(r"/espace-client/mot-de-passe/([\w-]+)")


def portal_member(client, email: str | None = None, *, full_name: str = "Awa Test", password: str | None = PASSWORD):
    """Personne rattachée à ``client`` (compte activé si ``password``)."""
    email = (email or client.email).lower()
    user = PortalUser.objects.filter(email__iexact=email).first() or PortalUser.objects.create(
        email=email, full_name=full_name)
    if password:
        user.password_hash = make_password(password)
        user.password_changed_at = user.email_verified_at = timezone.now()
        user.save(update_fields=["password_hash", "password_changed_at", "email_verified_at"])
    PortalMembership.objects.get_or_create(user=user, client=client)
    return user


def trust_device(api: APIClient, user: PortalUser) -> None:
    """Pose un cookie d'appareil de confiance : la connexion ne demande plus de code."""
    token = f"appareil-de-test-{user.id}"
    PortalDevice.objects.update_or_create(user=user, token_hash=accounts._digest(token),
                                          defaults={"expires_at": timezone.now() + timedelta(days=30),
                                                    "revoked_at": None})
    api.cookies[accounts.DEVICE_COOKIE] = token


def portal_api(client, email: str | None = None, *, company=None) -> APIClient:
    """Session de l'espace client ouverte pour une personne de ``client`` (appareil de confiance)."""
    user = portal_member(client, email)
    api = APIClient()
    trust_device(api, user)
    r = api.post("/api/portal/login", {"email": user.email, "password": PASSWORD}, format="json")
    assert r.status_code == 200, r.content
    data = r.json()["data"]
    if data["step"] == "company":
        r = api.post("/api/portal/select-company", {"clientId": str((company or client).id)}, format="json")
        assert r.status_code == 200, r.content
    else:
        assert data["step"] == "done", data
    return api


def last_code(mailoutbox) -> str:
    for mail in reversed(mailoutbox):
        found = OTP.search(mail.body)
        if found and "code" in mail.subject.lower():
            return found.group(1)
    raise AssertionError("aucun code e-mail envoyé")
