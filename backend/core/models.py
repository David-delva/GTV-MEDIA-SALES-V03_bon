"""Classes abstraites communes (B7) et modèles transverses (F1 à F5).

Décision B8 : les ``ON DELETE CASCADE`` du SQL sont portés par ``on_delete=models.CASCADE``
(classique, gérée par Django) et non ``DB_CASCADE``, car ce dernier ne déclenche pas
``pre_delete`` / ``post_delete`` ; on garde ainsi la possibilité d'utiliser des signaux.
"""

import uuid

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import models
from django.utils import timezone


class UUIDModel(models.Model):
    """Clé primaire UUID générée côté Python (pas besoin de pgcrypto)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    class Meta:
        abstract = True


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)  # remplace le trigger SQL set_updated_at

    class Meta:
        abstract = True


class SoftDeleteModel(models.Model):
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        abstract = True

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None

    def soft_delete(self) -> None:
        self.deleted_at = timezone.now()
        self.save(update_fields=["deleted_at"])

    def restore(self) -> None:
        self.deleted_at = None
        self.save(update_fields=["deleted_at"])


# ---------------------------------------------------------------------------
# Modèles transverses (F1 à F5) — SQL 003
# ---------------------------------------------------------------------------


class Setting(models.Model):
    """Paramètres globaux (TVA, devise, secteurs interdits…). Clé texte = clé primaire."""

    key = models.CharField(max_length=100, primary_key=True)
    value = models.JSONField()  # pas de NULL : ``0``, ``[]`` et ``false`` sont des valeurs valides
    label = models.CharField(max_length=200, blank=True, null=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return self.key


class ImmutableQuerySet(models.QuerySet):
    """Interdit les modifications et suppressions en masse (F6)."""

    def update(self, **kwargs):
        raise PermissionDenied("Le journal d'audit est inaltérable.")

    def delete(self):
        raise PermissionDenied("Le journal d'audit est inaltérable.")


class AuditLog(UUIDModel):
    """Journal inaltérable (§13, §11.3) : insertion seule, jamais de modification."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
    )
    action = models.CharField(max_length=50)  # ex. RATE_CARD_ACTIVATED
    entity = models.CharField(max_length=50)
    entity_id = models.UUIDField(null=True, blank=True)
    before = models.JSONField(blank=True, null=True)
    after = models.JSONField(blank=True, null=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True, null=True)
    occurred_at = models.DateTimeField(default=timezone.now)

    objects = ImmutableQuerySet.as_manager()

    class Meta:
        indexes = [
            models.Index(fields=["entity", "entity_id", "-occurred_at"], name="idx_audit_entity"),
            models.Index(fields=["user", "-occurred_at"], name="idx_audit_user"),
            models.Index(fields=["action", "-occurred_at"], name="idx_audit_action"),
        ]

    def save(self, *args, **kwargs):
        # La clé UUID existe dès l'instanciation : on teste ``_state.adding``, pas ``pk``.
        if not self._state.adding:
            raise PermissionDenied("Le journal d'audit est inaltérable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionDenied("Le journal d'audit est inaltérable.")

    def __str__(self) -> str:
        return f"{self.occurred_at:%Y-%m-%d %H:%M} {self.action}"


class TrashItem(UUIDModel):
    """Élément de la corbeille : copie sérialisée d'une donnée supprimée (voir ``core.trash``)."""

    class Kind(models.TextChoices):
        RATE_CARD_LINE = "rate_card_line", "Assistant de campagne / ligne tarifaire"
        QUOTE = "quote", "Devis"
        FOLLOW_UP = "follow_up", "Relance"
        QUOTE_LINE = "quote_line", "Ligne de devis"
        AD_BREAK = "ad_break", "Écran publicitaire"
        QUOTE_REQUEST = "quote_request", "Demande de devis"

    kind = models.CharField(max_length=30, choices=Kind.choices)
    label = models.CharField(max_length=255)
    object_id = models.UUIDField()
    data = models.TextField()
    extra = models.JSONField(default=dict, blank=True)
    deleted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    deleted_at = models.DateTimeField(default=timezone.now)

    class Meta:
        indexes = [models.Index(fields=["-deleted_at"], name="idx_trash_deleted_at")]

    def __str__(self) -> str:
        return self.label


class AnalyticsEvent(UUIDModel):
    """Collecte comportementale anonymisée (M12)."""

    session_key = models.CharField(max_length=64)
    event_type = models.CharField(max_length=50)  # ex. FORMAT_VIEWED
    entity_type = models.CharField(max_length=30, blank=True, null=True)
    entity_id = models.UUIDField(null=True, blank=True)
    payload = models.JSONField(blank=True, null=True)
    page = models.CharField(max_length=255, blank=True, null=True)
    referrer = models.CharField(max_length=255, blank=True, null=True)
    device = models.CharField(max_length=20, blank=True, null=True)
    occurred_at = models.DateTimeField(default=timezone.now)

    class Meta:
        indexes = [
            models.Index(fields=["event_type", "-occurred_at"], name="idx_analytics_event"),
            models.Index(fields=["session_key", "-occurred_at"], name="idx_analytics_session"),
        ]


class Notification(UUIDModel):
    """File d'envoi (M15)."""

    class Channel(models.TextChoices):
        EMAIL = "email", "E-mail"
        INTERNAL = "internal", "Interne"
        SMS = "sms", "SMS"

    class Status(models.TextChoices):
        PENDING = "PENDING", "En attente"
        SENT = "SENT", "Envoyée"
        FAILED = "FAILED", "Échec"
        CANCELLED = "CANCELLED", "Annulée"

    channel = models.CharField(max_length=20, choices=Channel.choices)
    template_code = models.CharField(max_length=50)
    recipient = models.CharField(max_length=200)
    payload = models.JSONField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    sent_at = models.DateTimeField(null=True, blank=True)
    error = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)


class ImportJob(UUIDModel):
    """Traçabilité des imports de données de référence (§11.2)."""

    class Kind(models.TextChoices):
        RATE_CARD = "rate_card", "Grille tarifaire"
        AUDIENCE = "audience", "Audience"
        COEFFICIENT = "coefficient", "Coefficients"

    class Status(models.TextChoices):
        PENDING = "PENDING", "En attente"
        PRECHECK_OK = "PRECHECK_OK", "Pré-contrôle OK"
        PRECHECK_FAIL = "PRECHECK_FAIL", "Pré-contrôle en échec"
        VALIDATED = "VALIDATED", "Validé"
        ACTIVATED = "ACTIVATED", "Activé"
        REJECTED = "REJECTED", "Rejeté"

    kind = models.CharField(max_length=20, choices=Kind.choices)
    file_path = models.CharField(max_length=500)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    rows_total = models.PositiveIntegerField(null=True, blank=True)
    rows_ok = models.PositiveIntegerField(null=True, blank=True)
    rows_error = models.PositiveIntegerField(null=True, blank=True)
    error_report = models.JSONField(blank=True, null=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="uploaded_import_jobs"
    )
    validated_by = models.ForeignKey(  # second validateur (§11.2)
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="validated_import_jobs",
    )
    activated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
