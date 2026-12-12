# backend/projects/serializers.py
from rest_framework import serializers

from crm.models import Client
from pricing.models import RateCardLine

from .models import Project, ProjectFollowUp, Simulation

MAX_SIMULATION_LINES = 200
MAX_LINE_QUANTITY = 100_000


class ProjectSerializer(serializers.ModelSerializer):
    """``ProjectDto`` du frontend, + champs utiles à l'administration (K10)."""

    client_id = serializers.UUIDField(read_only=True)
    rate_card_id = serializers.UUIDField(read_only=True)
    owner_id = serializers.UUIDField(read_only=True)
    client_name = serializers.CharField(source="client.name", read_only=True)
    owner_name = serializers.CharField(source="owner.name", read_only=True)
    order = serializers.SerializerMethodField()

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
            "order",
        )
        read_only_fields = fields

    def get_order(self, project):
        """Commande = devis accepté du projet, avec sa facture en cours (``None`` avant l'accord)."""
        accepted = next((q for q in project.quotes.all() if q.status == "ACCEPTED"), None)
        if accepted is None:
            return None
        invoice = next(
            (i for i in accepted.invoices.all() if i.kind == "INVOICE" and i.status != "CANCELLED"),
            None,
        )
        return {
            "quote_id": accepted.id,
            "quote_reference": accepted.reference,
            "total_ttc": accepted.total_ttc,
            "currency": accepted.currency,
            "accepted_at": accepted.client_decision_at,
            "invoice": None
            if invoice is None
            else {
                "id": invoice.id,
                "reference": invoice.reference,
                "status": invoice.status,
                "sent_at": invoice.sent_at,
                "total_ttc": invoice.total_ttc,
                "amount_paid": invoice.amount_paid,
            },
        }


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


class ProjectUpdateSerializer(ProjectCreateSerializer):
    """``PATCH /projects/:id`` : mêmes champs que la création, tous facultatifs (partial)."""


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


# ── Simulations sauvegardées ─────────────────────────────────────────────────


class SimulationLineInputSerializer(serializers.Serializer):
    """Choix du commercial pour une ligne : le prix est relu dans la grille, jamais reçu."""

    format_id = serializers.UUIDField()
    daypart = serializers.ChoiceField(choices=RateCardLine.Daypart.choices)
    channel = serializers.CharField(max_length=50)
    quantity = serializers.IntegerField(min_value=0, max_value=MAX_LINE_QUANTITY)
    discount_pct = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=100, default=0
    )
    is_locked = serializers.BooleanField(default=False)
    scoring = serializers.JSONField(required=False, allow_null=True)  # conservé pour l'affichage


class SimulationCreateSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=150, required=False, allow_blank=True, allow_null=True)
    lines = SimulationLineInputSerializer(many=True, max_length=MAX_SIMULATION_LINES)

    def validate_lines(self, lines):
        keys = [(str(i["format_id"]), i["daypart"], i["channel"]) for i in lines]
        if len(keys) != len(set(keys)):
            raise serializers.ValidationError(
                "Une même option ne peut figurer deux fois dans le plan."
            )
        return lines


class SimulationSerializer(serializers.ModelSerializer):
    """Simulation restituée au simulateur : lignes enrichies (libellés, prix) + totaux."""

    project_id = serializers.UUIDField(read_only=True)
    rate_card_id = serializers.UUIDField(read_only=True)
    lines = serializers.SerializerMethodField()
    total_gross = serializers.SerializerMethodField()
    tva_rate = serializers.SerializerMethodField()

    class Meta:
        model = Simulation
        fields = (
            "id",
            "project_id",
            "rate_card_id",
            "label",
            "lines",
            "total_gross",
            "total_ht",
            "total_ttc",
            "tva_rate",
            "created_at",
        )
        read_only_fields = fields

    def get_lines(self, obj) -> list:
        return (obj.outputs or {}).get("lines", [])

    def get_total_gross(self, obj):
        return (obj.outputs or {}).get("total_gross")

    def get_tva_rate(self, obj):
        return (obj.outputs or {}).get("tva_rate")
