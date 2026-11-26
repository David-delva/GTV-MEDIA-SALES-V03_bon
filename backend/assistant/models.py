"""Assistant de campagne (D7 à D9) — SQL 003."""

from django.db import models

from core.models import UUIDModel


class AssistantSession(UUIDModel):
    class Status(models.TextChoices):
        IN_PROGRESS = "IN_PROGRESS", "En cours"
        COMPLETED = "COMPLETED", "Terminée"
        ABANDONED = "ABANDONED", "Abandonnée"

    class Source(models.TextChoices):
        WEB = "web", "Web"
        MOBILE = "mobile", "Mobile"
        EXPRESS = "express", "Express"

    project = models.ForeignKey(
        "projects.Project",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="assistant_sessions",
    )
    session_key = models.CharField(max_length=64, unique=True)  # clé anonyme pour reprise
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.IN_PROGRESS)
    current_step = models.PositiveIntegerField(default=1)
    weight_set = models.ForeignKey(
        "scoring.ScoringWeightSet", on_delete=models.PROTECT, related_name="assistant_sessions"
    )
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    source = models.CharField(max_length=20, choices=Source.choices, blank=True, null=True)


class AssistantAnswer(UUIDModel):
    session = models.ForeignKey(AssistantSession, on_delete=models.CASCADE, related_name="answers")
    question_code = models.CharField(max_length=20)  # ex. Q1, Q2b
    value = models.JSONField()
    answered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["session", "question_code"], name="uq_assistant_answer_question"
            ),
        ]


class Recommendation(UUIDModel):
    session = models.ForeignKey(
        AssistantSession, on_delete=models.CASCADE, related_name="recommendations"
    )
    format = models.ForeignKey(
        "catalog.Format", on_delete=models.PROTECT, related_name="recommendations"
    )
    score = models.DecimalField(max_digits=5, decimal_places=2)
    criteria_scores = models.JSONField()  # détail C1 à C6
    reasons = models.JSONField()  # justifications en langage naturel
    flags = models.JSONField(null=True, blank=True)  # ex. AUDIENCE_NON_COMMUNIQUEE
    rank = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["session", "format"], name="uq_recommendation_format"),
        ]
