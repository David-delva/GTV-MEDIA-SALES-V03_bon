"""Référentiels de diffusion (C2) — SQL 001, 003."""

from django.db import models

from core.models import SoftDeleteModel, UUIDModel


class Format(UUIDModel):
    class Category(models.TextChoices):
        SPOT = "SPOT", "Spot"
        PARRAINAGE = "PARRAINAGE", "Parrainage"
        HABILLAGE = "HABILLAGE", "Habillage"
        AUTRE = "AUTRE", "Autre"

    code = models.CharField(max_length=50, unique=True)  # ex. SPOT_30S
    label = models.CharField(max_length=100)
    category = models.CharField(max_length=20, choices=Category.choices)
    duration_sec = models.PositiveIntegerField(null=True, blank=True)  # null : non applicable
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return self.code


class FormatImage(models.Model):
    """Visuel d'un format, affiché sur le site public à la place de l'image par défaut.

    Le fichier est stocké en base (sauvegardé avec elle, aucun dossier média à servir), dans
    une table à part pour ne pas charger les octets à chaque lecture des formats.
    """

    format = models.OneToOneField(
        Format, on_delete=models.CASCADE, primary_key=True, related_name="image"
    )
    content = models.BinaryField()  # WEBP normalisé : voir catalog.images
    digest = models.CharField(max_length=64)  # SHA-256 : version dans l'URL (cache navigateur)
    updated_at = models.DateTimeField(auto_now=True)


class Support(UUIDModel):
    class Type(models.TextChoices):
        TV = "tv", "Télévision"
        DIGITAL = "digital", "Digital"
        RADIO = "radio", "Radio"

    code = models.CharField(max_length=50, unique=True)
    label = models.CharField(max_length=100)
    type = models.CharField(max_length=20, choices=Type.choices)
    description = models.TextField(blank=True, null=True)
    is_active = models.BooleanField(default=True)

    def __str__(self) -> str:
        return self.code


class Program(UUIDModel, SoftDeleteModel):
    support = models.ForeignKey(Support, on_delete=models.PROTECT, related_name="programs")
    label = models.CharField(max_length=150)
    genre = models.CharField(max_length=50, blank=True, null=True)
    description = models.TextField(blank=True, null=True)
    target_hint = models.CharField(max_length=100, blank=True, null=True)
    broadcast_pattern = models.JSONField(blank=True, null=True)  # jours/heures de diffusion

    def __str__(self) -> str:
        return self.label


class Slot(UUIDModel):
    class Daypart(models.TextChoices):
        PRIME = "PRIME", "Prime"
        DAY = "DAY", "Journée"
        NUIT = "NUIT", "Nuit"
        WEEKEND = "WEEKEND", "Week-end"

    program = models.ForeignKey(
        Program, on_delete=models.PROTECT, null=True, blank=True, related_name="slots"
    )
    daypart_code = models.CharField(max_length=20, choices=Daypart.choices)
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    days = models.JSONField(blank=True, null=True)  # ex. ["LUN", "MAR"]
    availability = models.JSONField(blank=True, null=True)  # périodes de disponibilité


class FormatSupport(UUIDModel):
    """Liaison format ↔ support ↔ créneau.

    La clé primaire SQL composite (format, support) devient une contrainte d'unicité :
    Django 6.1 ne gère pas de clé primaire composite pour ce besoin sans surcoût.
    """

    format = models.ForeignKey(Format, on_delete=models.PROTECT, related_name="format_supports")
    support = models.ForeignKey(Support, on_delete=models.PROTECT, related_name="format_supports")
    slot = models.ForeignKey(
        Slot, on_delete=models.PROTECT, null=True, blank=True, related_name="format_supports"
    )
    eligible = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["format", "support"], name="uq_format_support"),
        ]
