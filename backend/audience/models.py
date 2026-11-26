"""Données d'audience (C4) — SQL 001. Toutes les métriques sont nullables (mode dégradé)."""

from django.db import models
from django.db.models import Q

from catalog.models import Format
from core.models import UUIDModel


class AudienceDataset(UUIDModel):
    format = models.ForeignKey(Format, on_delete=models.PROTECT, related_name="audience_datasets")
    daypart = models.CharField(max_length=20)
    channel = models.CharField(max_length=50)
    period_start = models.DateField()
    period_end = models.DateField()
    source = models.CharField(max_length=100)  # ex. MEDIAMETRIE_GABON, INTERNE_GTV
    target_segment = models.CharField(max_length=100)  # ex. FEMMES_25_49
    grp = models.DecimalField(max_digits=8, decimal_places=3, null=True, blank=True)
    reach_pct = models.DecimalField(max_digits=6, decimal_places=3, null=True, blank=True)
    affinity_index = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    imported_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(period_end__gt=models.F("period_start")), name="chk_audience_period"
            ),
            models.CheckConstraint(
                condition=Q(reach_pct__isnull=True) | Q(reach_pct__range=(0, 100)),
                name="chk_audience_reach",
            ),
        ]
        indexes = [
            # "-period_end" = ordre décroissant : fields et expressions s'excluent mutuellement
            models.Index(
                fields=["format", "daypart", "channel", "target_segment", "-period_end"],
                name="audience_lookup_idx",
            ),
        ]