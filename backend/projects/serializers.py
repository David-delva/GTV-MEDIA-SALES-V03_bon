# backend/projects/serializers.py
from rest_framework import serializers

from crm.models import Client

from .models import Project, ProjectFollowUp


class ProjectSerializer(serializers.ModelSerializer):
    """``ProjectDto`` du frontend, + champs utiles à l'administration (K10)."""

    client_id = serializers.UUIDField(read_only=True)
    rate_card_id = serializers.UUIDField(read_only=True)
    owner_id = serializers.UUIDField(read_only=True)
    client_name = serializers.CharField(source="client.name", read_only=True)
    owner_name = serializers.CharField(source="owner.name", read_only=True)

    class Meta:
        model = Project
        fields = (
            "id",
            "reference",
            "title",
            "client_id",
            "status",
            "campaign_start",
            "campaign_end",
            "budget_target",
            "rate_card_id",
            "scoring_snapshot",
            "client_name",
            "owner_id",
            "owner_name",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class ProjectListQuerySerializer(serializers.Serializer):
    """Filtres de ``GET /projects`` (paramètres d'URL en camelCase)."""

    status = serializers.ChoiceField(choices=Project.Status.choices, required=False)
    clientId = serializers.UUIDField(required=False)  # noqa: N815
    ownerId = serializers.UUIDField(required=False)  # noqa: N815
    q = serializers.CharField(max_length=100, required=False)


class ProjectCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    client_id = serializers.PrimaryKeyRelatedField(
        source="client", queryset=Client.objects.filter(is_active=True)
    )
    campaign_start = serializers.DateField(required=False, allow_null=True)
    campaign_end = serializers.DateField(required=False, allow_null=True)
    budget_target = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=0, required=False, allow_null=True
    )

    def validate(self, attrs):
        start, end = attrs.get("campaign_start"), attrs.get("campaign_end")
        if start and end and end < start:
            raise serializers.ValidationError(
                {"campaign_end": "La fin de campagne ne peut pas précéder son début."}
            )
        return attrs


class ProjectStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Project.Status.choices)


class ProjectSubmitSerializer(serializers.Serializer):
    scoring_snapshot = serializers.JSONField()

    def validate_scoring_snapshot(self, value):
        if not isinstance(value, dict) or not value:
            raise serializers.ValidationError("Un objet JSON non vide est attendu.")
        return value


class FollowUpSerializer(serializers.ModelSerializer):
    project_id = serializers.UUIDField(read_only=True)
    author_id = serializers.UUIDField(read_only=True)
    author_name = serializers.CharField(source="author.name", read_only=True)

    class Meta:
        model = ProjectFollowUp
        fields = (
            "id",
            "project_id",
            "author_id",
            "author_name",
            "note",
            "due_date",
            "completed_at",
            "created_at",
        )
        read_only_fields = fields


class FollowUpCreateSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=2000)  # espaces de bord retirés, 1 caractère minimum
    due_date = serializers.DateField()


class FollowUpUpdateSerializer(serializers.Serializer):
    """PATCH partiel ; ``completed`` coche (true) ou rouvre (false) la relance."""

    note = serializers.CharField(max_length=2000, required=False)
    due_date = serializers.DateField(required=False)
    completed = serializers.BooleanField(required=False)
