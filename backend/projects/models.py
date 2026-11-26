"""Projets, relances, simulations (D4 à D6) — SQL 001, 003, 008."""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Length, Trim
from django.db.models.lookups import GreaterThanOrEqual, LessThanOrEqual

from core.models import TimeStampedModel, UUIDModel


class Project(UUIDModel, TimeStampedModel):
    """Devis/campagne en construction. ``updated_at`` remplace le trigger SQL ``set_updated_at``."""

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Brouillon"
        SUBMITTED = "SUBMITTED", "Soumis"
        NEGOTIATION = "NEGOTIATION", "Négociation"
        CLOSED_WON = "CLOSED_WON", "Gagné"
        CLOSED_LOST = "CLOSED_LOST", "Perdu"

    reference = models.CharField(max_length=30, unique=True)  # PRJ-AAAA-NNNN
    title = models.CharField(max_length=200)
    client = models.ForeignKey("crm.Client", on_delete=models.PROTECT, related_name="projects")
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="owned_projects"
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    campaign_start = models.DateField(null=True, blank=True)
    campaign_end = models.DateField(null=True, blank=True)
    budget_target = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    rate_card = models.ForeignKey(
        "pricing.RateCard", on_delete=models.PROTECT, related_name="projects"
    )
    scoring_snapshot = models.JSONField(null=True, blank=True)  # figé à SUBMITTED

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(campaign_end__isnull=True)
                | Q(campaign_start__isnull=True)
                | Q(campaign_end__gte=models.F("campaign_start")),
                name="chk_project_campaign_dates",
            ),
        ]

    def __str__(self) -> str:
        return self.reference


class ProjectFollowUp(UUIDModel):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="follow_ups")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="project_follow_ups"
    )
    note = models.CharField(max_length=2000)
    due_date = models.DateField()
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(GreaterThanOrEqual(Length(Trim("note")), 1))
                & Q(LessThanOrEqual(Length(Trim("note")), 2000)),
                name="chk_follow_up_note_length",
            ),
        ]
        indexes = [
            models.Index(
                fields=["due_date", "project"],
                condition=Q(completed_at__isnull=True),
                name="fup_open_due_idx",
            ),
        ]


class Simulation(UUIDModel):
    """Scénario sauvegardé ; ``rate_card`` et ``weight_set`` figés à la création (RG-S04)."""

    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="simulations")
    label = models.CharField(max_length=150, blank=True, null=True)
    inputs = models.JSONField()
    outputs = models.JSONField()
    total_ht = models.DecimalField(max_digits=14, decimal_places=2)
    total_ttc = models.DecimalField(max_digits=14, decimal_places=2)
    grp = models.DecimalField(max_digits=8, decimal_places=3, null=True, blank=True)
    cpm = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    data_flags = models.JSONField(null=True, blank=True)
    rate_card = models.ForeignKey(
        "pricing.RateCard", on_delete=models.PROTECT, related_name="simulations"
    )
    weight_set = models.ForeignKey(
        "scoring.ScoringWeightSet",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="simulations",
    )
    created_at = models.DateTimeField(auto_now_add=True)
