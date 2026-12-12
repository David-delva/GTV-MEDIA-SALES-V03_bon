"""Demandes de devis, devis, rendez-vous, messagerie, GED, jetons de suivi (E1 à E7).

SQL 003, 004 (demandes visiteurs sans projet, ``campaign_brief``, ``plan_snapshot``,
``rate_card``, index partiels) et 010 (``reminder_sent_at``).
"""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from core.models import SoftDeleteModel, UUIDModel


class QuoteRequest(UUIDModel, SoftDeleteModel):
    class Status(models.TextChoices):
        BROUILLON = "BROUILLON", "Brouillon"
        SOUMISE = "SOUMISE", "Soumise"
        ACCUSE_RECU = "ACCUSE_RECU", "Accusé de réception"
        EN_QUALIFICATION = "EN_QUALIFICATION", "En qualification"
        EN_ATTENTE_CLIENT = "EN_ATTENTE_CLIENT", "En attente client"
        DEVIS_EN_PREPARATION = "DEVIS_EN_PREPARATION", "Devis en préparation"
        DEVIS_ENVOYE = "DEVIS_ENVOYE", "Devis envoyé"
        AJUSTEMENT_DEMANDE = "AJUSTEMENT_DEMANDE", "Ajustement demandé"
        ACCEPTE = "ACCEPTE", "Accepté"
        REFUSE = "REFUSE", "Refusé"
        EXPIRE = "EXPIRE", "Expiré"
        CLOS = "CLOS", "Clos"

    reference = models.CharField(max_length=30, unique=True)
    # Nullable depuis SQL 004 : une demande visiteur est un prospect, sans projet interne.
    project = models.ForeignKey(
        "projects.Project",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="quote_requests",
    )
    advertiser = models.ForeignKey(
        "crm.Advertiser", on_delete=models.PROTECT, related_name="quote_requests"
    )
    contact = models.ForeignKey(
        "crm.Contact", on_delete=models.PROTECT, related_name="quote_requests"
    )
    objective = models.TextField(blank=True, null=True)
    message = models.TextField(blank=True, null=True)
    attachments = models.JSONField(blank=True, null=True)
    campaign_brief = models.JSONField(blank=True, null=True)  # 004
    plan_snapshot = models.JSONField(blank=True, null=True)  # 004
    rate_card = models.ForeignKey(  # 004
        "pricing.RateCard",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="quote_requests",
    )
    status = models.CharField(max_length=30, choices=Status.choices, default=Status.SOUMISE)
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="assigned_quote_requests",
    )
    submitted_at = models.DateTimeField(null=True, blank=True)
    first_reply_at = models.DateTimeField(null=True, blank=True)
    sla_due_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            # Boîte de réception visiteurs (SQL 004)
            models.Index(
                fields=["status", "-submitted_at"],
                condition=Q(deleted_at__isnull=True),
                name="qr_visitor_inbox_idx",
            ),
        ]

    def __str__(self) -> str:
        return self.reference


class Quote(UUIDModel):
    """Devis officiel (R2), généré depuis un projet soumis. Une nouvelle version remplace la
    précédente (``REPLACED``) sans la modifier."""

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Brouillon"
        SENT = "SENT", "Envoyé"
        ACCEPTED = "ACCEPTED", "Accepté"
        REFUSED = "REFUSED", "Refusé"
        EXPIRED = "EXPIRED", "Expiré"
        REPLACED = "REPLACED", "Remplacé"
        CANCELLED = "CANCELLED", "Annulé"  # commande annulée après accord : places rendues

    class DecidedVia(models.TextChoices):
        STAFF = "STAFF", "Saisi par GTV"
        PORTAL = "PORTAL", "Espace client"

    reference = models.CharField(max_length=30, unique=True, null=True, blank=True)  # DEV-AAAA-NNNN
    quote_request = models.ForeignKey(
        QuoteRequest, on_delete=models.PROTECT, null=True, blank=True, related_name="quotes"
    )
    project = models.ForeignKey(
        "projects.Project", on_delete=models.PROTECT, null=True, blank=True, related_name="quotes"
    )
    client = models.ForeignKey(
        "crm.Client", on_delete=models.PROTECT, null=True, blank=True, related_name="quotes"
    )
    version = models.PositiveIntegerField(default=1)
    subject = models.CharField(
        max_length=200, blank=True, default=""
    )  # objet d'un devis sans projet
    total_ht = models.DecimalField(max_digits=14, decimal_places=2)
    tva_rate = models.DecimalField(max_digits=5, decimal_places=2)  # paramétré par GTV (RG-11)
    total_tva = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total_ttc = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=4, default="FCFA")
    valid_until = models.DateField(null=True, blank=True)  # fixée à l'envoi
    decided_via = models.CharField(max_length=10, choices=DecidedVia.choices, null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="created_quotes",
    )
    created_at = models.DateTimeField(default=timezone.now)
    conditions = models.TextField(blank=True, null=True)
    validity_days = models.PositiveIntegerField(default=30)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="approved_quotes",
    )
    sent_at = models.DateTimeField(null=True, blank=True)
    client_decision_at = models.DateTimeField(null=True, blank=True)
    decision_reason = models.TextField(blank=True, null=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)  # annulation d'une commande
    cancel_reason = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["quote_request", "version"], name="uq_quote_version"),
            models.UniqueConstraint(fields=["project", "version"], name="uq_quote_project_version"),
            models.CheckConstraint(
                condition=Q(project__isnull=False)
                | Q(quote_request__isnull=False)
                | Q(client__isnull=False),
                name="chk_quote_has_origin",
            ),
        ]
        indexes = [models.Index(fields=["client", "status"], name="quote_client_status_idx")]

    def __str__(self) -> str:
        return (
            self.reference
            or f"{self.project_id or self.quote_request_id or self.client_id} v{self.version}"
        )

    @property
    def title(self) -> str:
        return self.project.title if self.project_id else (self.subject or "Devis direct")

    @property
    def owner(self):
        """Commercial responsable : celui du projet, sinon l'auteur du devis."""
        return self.project.owner if self.project_id else self.created_by


class QuoteLine(UUIDModel):
    quote = models.ForeignKey(Quote, on_delete=models.CASCADE, related_name="lines")
    label = models.CharField(max_length=200)
    format = models.ForeignKey(
        "catalog.Format",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="quote_lines",
    )
    daypart = models.CharField(max_length=20, blank=True, null=True)
    channel = models.CharField(max_length=50, blank=True, null=True)
    # écran publicitaire choisi (facultatif) : heure de passage prévue
    ad_break = models.ForeignKey(
        "AdBreak", on_delete=models.PROTECT, null=True, blank=True, related_name="lines"
    )
    start_date = models.DateField(null=True, blank=True)  # période de diffusion
    end_date = models.DateField(null=True, blank=True)
    quantity = models.PositiveIntegerField()
    unit_price_ht = models.DecimalField(max_digits=12, decimal_places=2)
    discount_pct = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    discount_max_pct = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    total_ht = models.DecimalField(max_digits=14, decimal_places=2)
    sort_order = models.IntegerField(default=0)

    class Meta:
        ordering = ["sort_order"]
        constraints = [
            # PositiveIntegerField autorise 0 : la contrainte SQL ``quantity > 0`` est reprise ici.
            models.CheckConstraint(condition=Q(quantity__gt=0), name="chk_quote_line_quantity"),
            models.CheckConstraint(
                condition=Q(start_date__isnull=True, end_date__isnull=True)
                | Q(start_date__isnull=False, end_date__gte=models.F("start_date")),
                name="chk_quote_line_period",
            ),
        ]
        indexes = [
            models.Index(fields=["channel", "start_date", "end_date"], name="quote_line_period_idx")
        ]


class AdBreak(UUIDModel):
    """Écran publicitaire : coupure à une heure prévue, avec une durée vendable en secondes."""

    channel = models.CharField(max_length=50)
    daypart = models.CharField(max_length=20)
    label = models.CharField(max_length=100)
    air_time = models.TimeField()  # heure indicative (heures et minutes)
    days = models.JSONField(
        default=list, blank=True
    )  # 0 = lundi … 6 = dimanche ; vide : tous les jours
    duration_s = models.PositiveIntegerField()
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["channel", "air_time", "label"]
        constraints = [
            models.CheckConstraint(condition=Q(duration_s__gt=0), name="chk_ad_break_duration")
        ]

    def __str__(self) -> str:
        return f"{self.channel} {self.air_time:%H:%M} {self.label}"


class SlotCapacity(UUIDModel):
    """Nombre de passages vendables par jour sur une chaîne et une tranche."""

    channel = models.CharField(max_length=50)
    daypart = models.CharField(max_length=20)
    spots_per_day = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["channel", "daypart"], name="uq_slot_capacity"),
            models.CheckConstraint(
                condition=Q(spots_per_day__gt=0), name="chk_slot_capacity_positive"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.channel} {self.daypart} : {self.spots_per_day}"


class Appointment(UUIDModel):
    class Type(models.TextChoices):
        CALLBACK = "callback", "Rappel"
        VIDEO = "video", "Visioconférence"
        PHONE = "phone", "Téléphone"
        ONSITE = "onsite", "Sur site"

    class Status(models.TextChoices):
        PENDING = "PENDING", "En attente"
        CONFIRMED = "CONFIRMED", "Confirmé"
        CANCELLED = "CANCELLED", "Annulé"
        DONE = "DONE", "Terminé"

    quote_request = models.ForeignKey(
        QuoteRequest,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="appointments",
    )
    contact = models.ForeignKey(
        "crm.Contact", on_delete=models.PROTECT, related_name="appointments"
    )
    type = models.CharField(max_length=20, choices=Type.choices)
    slot_start = models.DateTimeField()
    slot_end = models.DateTimeField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="assigned_appointments",
    )
    notes = models.TextField(blank=True, null=True)
    # Unique + nullable : PostgreSQL autorise plusieurs NULL, comme le SQL d'origine.
    ics_uid = models.CharField(max_length=100, unique=True, null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(slot_end__gt=models.F("slot_start")), name="chk_appointment_slot"
            ),
        ]


class Message(UUIDModel):
    class AuthorType(models.TextChoices):
        PROSPECT = "PROSPECT", "Prospect"
        SALES = "SALES", "Commercial"
        SYSTEM = "SYSTEM", "Système"

    quote_request = models.ForeignKey(
        QuoteRequest, on_delete=models.PROTECT, null=True, blank=True, related_name="messages"
    )
    # Fil de discussion de l'espace client (R6) : un fil par entreprise.
    client = models.ForeignKey(
        "crm.Client", on_delete=models.PROTECT, null=True, blank=True, related_name="messages"
    )
    author_type = models.CharField(max_length=10, choices=AuthorType.choices)
    # Pas de FK : l'auteur est un utilisateur (SALES), un contact (PROSPECT) ou personne (SYSTEM).
    author_id = models.UUIDField(null=True, blank=True)
    body = models.TextField()
    attachments = models.JSONField(blank=True, null=True)
    is_internal = models.BooleanField(default=False)  # note interne, invisible du prospect
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(quote_request__isnull=False) | Q(client__isnull=False),
                name="chk_message_has_thread",
            ),
        ]
        indexes = [models.Index(fields=["client", "-created_at"], name="message_client_idx")]


class Document(UUIDModel):
    """Pièce jointe / GED.

    Décision E6 : colonnes à plat (``owner_type`` + ``owner_id``) plutôt que
    ``GenericForeignKey``, comme dans le SQL d'origine. Cela évite la dépendance à
    ``contenttypes`` et garde des types de propriétaire lisibles en base (``'quote_request'``).
    Contrepartie : aucune intégrité référentielle sur ``owner_id`` (à vérifier dans le code métier).
    """

    class Kind(models.TextChoices):
        BRIEF = "brief", "Brief"
        QUOTE = "quote", "Devis"
        TECHNICAL_SHEET = "technical_sheet", "Fiche technique"
        UPLOAD = "upload", "Fichier déposé"

    owner_type = models.CharField(max_length=30)  # 'quote_request', 'quote', …
    owner_id = models.UUIDField()
    kind = models.CharField(max_length=20, choices=Kind.choices)
    file_path = models.CharField(max_length=500)
    mime = models.CharField(max_length=100)
    size_bytes = models.PositiveBigIntegerField()
    version = models.PositiveIntegerField(default=1)
    sha256 = models.CharField(max_length=64)  # intégrité du fichier
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="documents",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["owner_type", "owner_id"], name="document_owner_idx")]


class TrackingToken(UUIDModel):
    """Lien de suivi public d'un prospect (RG-08). Seul le hachage SHA-256 est stocké."""

    token_hash = models.CharField(max_length=64, unique=True)
    subject_type = models.CharField(max_length=30)  # 'quote_request'
    subject_id = models.UUIDField()
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    use_count = models.PositiveIntegerField(default=0)
    reminder_sent_at = models.DateTimeField(null=True, blank=True)  # 010

    class Meta:
        indexes = [
            models.Index(
                fields=["subject_type", "subject_id", "expires_at"],
                condition=Q(revoked_at__isnull=True),
                name="tracking_token_active_idx",
            ),
        ]
