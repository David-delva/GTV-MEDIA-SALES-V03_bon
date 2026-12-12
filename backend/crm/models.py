"""CRM (D1 à D3) — SQL 001, 003, 006."""

from django.conf import settings
from django.db import models
from django.db.models.functions import Lower

from core.models import SoftDeleteModel, UUIDModel


class Client(UUIDModel):
    """Fiche entreprise unique : projets internes, devis, factures, espace client.

    Les coordonnées de facturation sont recopiées (figées) sur chaque facture émise : les
    modifier ensuite ne change pas une facture existante.
    """

    name = models.CharField(max_length=150)
    sector = models.CharField(max_length=50, blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # Facturation (R1)
    legal_name = models.CharField(max_length=200, blank=True, null=True)  # raison sociale
    tax_id = models.CharField(max_length=50, blank=True, null=True)  # NIF
    rccm = models.CharField(max_length=50, blank=True, null=True)
    address = models.CharField(max_length=255, blank=True, null=True)
    city = models.CharField(max_length=100, blank=True, null=True)
    country = models.CharField(max_length=100, default="Gabon")
    email = models.EmailField(max_length=150, blank=True, null=True)  # facturation + espace client
    phone = models.CharField(max_length=30, blank=True, null=True)
    consent_marketing = models.BooleanField(default=False)
    # Identité complète de la fiche (saisie par GTV, importée d'Excel ou complétée par le client)
    full_name = models.CharField(max_length=150, blank=True, null=True)  # nom complet
    civility = models.CharField(max_length=20, blank=True, null=True)  # civilité
    client_type = models.CharField(max_length=50, blank=True, null=True)  # type de client
    postal_code = models.CharField(max_length=20, blank=True, null=True)
    vat_number = models.CharField(max_length=50, blank=True, null=True)  # numéro de TVA
    legal_form = models.CharField(max_length=100, blank=True, null=True)  # forme juridique
    updated_at = models.DateTimeField(auto_now=True)
    # Compteurs de verrouillage de connexion à l'espace client
    access_failed_attempts = models.PositiveSmallIntegerField(default=0)
    access_locked_until = models.DateTimeField(null=True, blank=True)
    # Mot de passe de l'espace client (haché). ``pending_`` : mot de passe généré et envoyé par
    # e-mail, qui ne remplace l'actuel qu'à sa première utilisation.
    password_hash = models.CharField(max_length=200, blank=True, default="")
    pending_password_hash = models.CharField(max_length=200, blank=True, default="")
    pending_password_expires_at = models.DateTimeField(null=True, blank=True)
    # Portefeuille : commercial responsable de la relation (voir ``crm.assignment``).
    account_manager = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="managed_clients"
    )
    account_manager_since = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["is_active", "name"], name="client_active_name_idx")]
        constraints = [
            models.UniqueConstraint(Lower("name"), name="uq_client_name_ci"),
        ]

    def __str__(self) -> str:
        return self.name


class Advertiser(UUIDModel, SoftDeleteModel):
    class Size(models.TextChoices):
        PME = "PME", "PME"
        ETI = "ETI", "ETI"
        GE = "GE", "Grande entreprise"
        INSTITUTION = "INSTITUTION", "Institution"

    company_name = models.CharField(max_length=200)
    sector_code = models.CharField(max_length=50, blank=True, null=True)
    city = models.CharField(max_length=100, blank=True, null=True)
    country = models.CharField(max_length=100, default="Gabon")
    size = models.CharField(max_length=20, choices=Size.choices, blank=True, null=True)
    website = models.CharField(max_length=255, blank=True, null=True)
    tax_id = models.CharField(max_length=50, blank=True, null=True)  # NIF
    created_at = models.DateTimeField(auto_now_add=True)
    # Fiche entreprise unique (R1) : renseigné à la conversion de la demande en projet.
    client = models.ForeignKey(
        Client, on_delete=models.PROTECT, null=True, blank=True, related_name="advertisers"
    )

    def __str__(self) -> str:
        return self.company_name


class Contact(UUIDModel, SoftDeleteModel):
    advertiser = models.ForeignKey(Advertiser, on_delete=models.PROTECT, related_name="contacts")
    full_name = models.CharField(max_length=150)
    function = models.CharField(max_length=100, blank=True, null=True)
    email = models.EmailField(max_length=150)
    phone = models.CharField(max_length=30, blank=True, null=True)
    consent_marketing = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return self.full_name


class ClientAssignment(UUIDModel):
    """Historique des changements de commercial responsable d'un client."""

    class Source(models.TextChoices):
        MANUAL = "MANUAL", "Attribution"
        CLAIM = "CLAIM", "Prise en charge"
        AUTO = "AUTO", "Automatique"
        BULK = "BULK", "Réaffectation groupée"
        BACKFILL = "BACKFILL", "Reprise de l'existant"

    client = models.ForeignKey(Client, on_delete=models.CASCADE, related_name="assignments")
    previous = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    new = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    source = models.CharField(max_length=20, choices=Source.choices)
    reason = models.CharField(max_length=300, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["client", "-created_at"], name="client_assignment_idx")]
