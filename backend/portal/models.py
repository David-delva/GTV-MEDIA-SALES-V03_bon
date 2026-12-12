"""Comptes de l'espace client : des personnes, distinctes des comptes GTV (``accounts.User``).

Une personne (``PortalUser``) se connecte avec son e-mail et son mot de passe, puis un code reçu
par e-mail sur un appareil inconnu. Elle accède aux entreprises auxquelles elle est rattachée
(``PortalMembership``) ; tous les membres d'une entreprise ont les mêmes droits.

Rien n'est stocké en clair : mots de passe hachés (Django), jetons et codes par empreinte.
"""

from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from core.models import UUIDModel


class PortalUser(UUIDModel):
    email = models.EmailField(max_length=150)
    full_name = models.CharField(max_length=150, blank=True, default="")
    phone = models.CharField(max_length=30, blank=True, default="")
    password_hash = models.CharField(max_length=200, blank=True, default="")
    password_changed_at = models.DateTimeField(null=True, blank=True)
    email_verified_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    failed_attempts = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    last_login_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(Lower("email"), name="uq_portal_user_email_ci")]

    def __str__(self) -> str:
        return self.full_name or self.email

    @property
    def display_name(self) -> str:
        return self.full_name or self.email

    @property
    def is_activated(self) -> bool:
        return bool(self.password_hash)


class PortalMembership(UUIDModel):
    user = models.ForeignKey(PortalUser, on_delete=models.CASCADE, related_name="memberships")
    client = models.ForeignKey(
        "crm.Client", on_delete=models.CASCADE, related_name="portal_memberships"
    )
    invited_by_staff = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "client"], name="uq_portal_membership"),
            # une entreprise = un compte ; une adresse e-mail (un compte) = une entreprise
            models.UniqueConstraint(
                fields=["client"],
                condition=models.Q(revoked_at__isnull=True),
                name="uq_portal_one_account_per_client",
            ),
            models.UniqueConstraint(
                fields=["user"],
                condition=models.Q(revoked_at__isnull=True),
                name="uq_portal_one_client_per_account",
            ),
        ]


class PortalToken(UUIDModel):
    class Purpose(models.TextChoices):
        INVITE = "INVITE", "Activation du compte"
        RESET = "RESET", "Réinitialisation du mot de passe"

    user = models.ForeignKey(PortalUser, on_delete=models.CASCADE, related_name="tokens")
    purpose = models.CharField(max_length=10, choices=Purpose.choices)
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class PortalOtp(UUIDModel):
    user = models.ForeignKey(PortalUser, on_delete=models.CASCADE, related_name="otps")
    code_hash = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    consumed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class PortalDevice(UUIDModel):
    """Appareil de confiance : le cookie ``gtv_portal_device`` évite le code e-mail 30 jours."""

    user = models.ForeignKey(PortalUser, on_delete=models.CASCADE, related_name="devices")
    token_hash = models.CharField(max_length=64, unique=True)
    label = models.CharField(max_length=120, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)


class PortalSession(UUIDModel):
    user = models.ForeignKey(PortalUser, on_delete=models.CASCADE, related_name="sessions")
    client = models.ForeignKey("crm.Client", on_delete=models.CASCADE, related_name="+")
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["user", "revoked_at"], name="portal_session_user_idx")]


class PortalLoginEvent(UUIDModel):
    class Outcome(models.TextChoices):
        SUCCESS = "SUCCESS", "Connexion réussie"
        BAD_PASSWORD = "BAD_PASSWORD", "Mot de passe incorrect"
        LOCKED = "LOCKED", "Compte verrouillé"
        OTP_SENT = "OTP_SENT", "Code envoyé"
        OTP_FAILED = "OTP_FAILED", "Code incorrect"
        NEW_DEVICE = "NEW_DEVICE", "Nouvel appareil enregistré"
        UNKNOWN = "UNKNOWN", "Adresse inconnue"
        INACTIVE = "INACTIVE", "Accès désactivé"
        ACTIVATED = "ACTIVATED", "Compte activé"
        PASSWORD_RESET = "PASSWORD_RESET", "Mot de passe réinitialisé"

    user = models.ForeignKey(
        PortalUser, on_delete=models.CASCADE, null=True, blank=True, related_name="events"
    )
    email_tried = models.CharField(max_length=150, blank=True, default="")
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True, default="")
    outcome = models.CharField(max_length=20, choices=Outcome.choices)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "-created_at"], name="portal_event_user_idx")]


ACTIVE_MEMBERSHIP = Q(revoked_at__isnull=True, client__is_active=True)
