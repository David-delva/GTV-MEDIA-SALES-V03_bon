"""Poids et matrices de scoring éditables en back-office (C5) — SQL 003."""

from django.conf import settings
from django.db import models
from django.db.models import Q

from core.models import UUIDModel


class ScoringWeightSet(UUIDModel):
    version_label = models.CharField(max_length=100)
    weights = models.JSONField()  # poids des critères C1 à C6
    objective_matrix = models.JSONField()  # objectif × catégorie de format (C1)
    repetition_targets = models.JSONField()  # passages recommandés par objectif (C5)
    is_active = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="weight_sets"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            # Une seule version active à la fois
            models.UniqueConstraint(
                fields=["is_active"], condition=Q(is_active=True), name="uq_scoring_weight_active"
            ),
        ]

    def __str__(self) -> str:
        return self.version_label
