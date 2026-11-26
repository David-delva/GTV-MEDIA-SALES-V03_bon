"""CRM (D1 à D3) — SQL 001, 003, 006."""

from django.db import models

from core.models import SoftDeleteModel, UUIDModel


class Client(UUIDModel):
    name = models.CharField(max_length=150)
    sector = models.CharField(max_length=50, blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["is_active", "name"], name="client_active_name_idx")]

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
