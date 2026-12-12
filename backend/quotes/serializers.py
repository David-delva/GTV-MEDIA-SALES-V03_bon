"""Devis officiels (R2) — entrées et sorties de l'API."""

from rest_framework import serializers

from .models import Quote, QuoteLine


class QuoteLineSerializer(serializers.ModelSerializer):
    format_id = serializers.UUIDField(read_only=True, allow_null=True)
    ad_break_id = serializers.UUIDField(read_only=True, allow_null=True)
    air_time = serializers.SerializerMethodField()
    ad_break_label = serializers.SerializerMethodField()

    def get_air_time(self, line):
        return f"{line.ad_break.air_time:%H:%M}" if line.ad_break_id else None

    def get_ad_break_label(self, line):
        return line.ad_break.label if line.ad_break_id else None

    class Meta:
        model = QuoteLine
        fields = (
            "id",
            "label",
            "format_id",
            "daypart",
            "channel",
            "quantity",
            "unit_price_ht",
            "discount_pct",
            "discount_max_pct",
            "total_ht",
            "start_date",
            "end_date",
            "ad_break_id",
            "air_time",
            "ad_break_label",
        )
        read_only_fields = fields


def active_invoice(quote: Quote):
    for invoice in quote.invoices.all():
        if invoice.kind == "INVOICE" and invoice.status != "CANCELLED":
            return {
                "id": invoice.id,
                "reference": invoice.reference,
                "status": invoice.status,
                "sent_at": invoice.sent_at,
            }
    return None


class QuoteSerializer(serializers.ModelSerializer):
    """Liste (espace commercial)."""

    project_id = serializers.UUIDField(read_only=True, allow_null=True)
    project_reference = serializers.CharField(
        source="project.reference", read_only=True, allow_null=True
    )
    project_title = serializers.CharField(source="title", read_only=True)
    project_status = serializers.CharField(source="project.status", read_only=True, allow_null=True)
    client_id = serializers.UUIDField(read_only=True)
    client_name = serializers.CharField(source="client.name", read_only=True)
    client_email = serializers.CharField(source="client.email", read_only=True, allow_null=True)
    owner_name = serializers.CharField(source="owner.name", read_only=True, allow_null=True)
    invoice = serializers.SerializerMethodField()

    class Meta:
        model = Quote
        fields = (
            "id",
            "reference",
            "version",
            "status",
            "project_id",
            "project_reference",
            "project_title",
            "project_status",
            "client_id",
            "client_name",
            "client_email",
            "owner_name",
            "total_ht",
            "tva_rate",
            "total_tva",
            "total_ttc",
            "currency",
            "validity_days",
            "valid_until",
            "sent_at",
            "client_decision_at",
            "decision_reason",
            "decided_via",
            "created_at",
            "invoice",
        )
        read_only_fields = fields

    def get_invoice(self, quote):
        return active_invoice(quote)


class QuoteDetailSerializer(QuoteSerializer):
    lines = QuoteLineSerializer(many=True, read_only=True)

    class Meta(QuoteSerializer.Meta):
        fields = (
            *QuoteSerializer.Meta.fields,
            "conditions",
            "cancelled_at",
            "cancel_reason",
            "lines",
        )
        read_only_fields = fields


class PortalQuoteSerializer(serializers.ModelSerializer):
    """Espace client : aucune donnée interne (commercial, motif saisi en interne…)."""

    project_title = serializers.CharField(source="title", read_only=True)
    campaign_start = serializers.DateField(
        source="project.campaign_start", read_only=True, allow_null=True
    )
    campaign_end = serializers.DateField(
        source="project.campaign_end", read_only=True, allow_null=True
    )
    lines = QuoteLineSerializer(many=True, read_only=True)
    can_decide = serializers.SerializerMethodField()

    class Meta:
        model = Quote
        fields = (
            "id",
            "reference",
            "version",
            "status",
            "project_title",
            "campaign_start",
            "campaign_end",
            "total_ht",
            "tva_rate",
            "total_tva",
            "total_ttc",
            "currency",
            "valid_until",
            "sent_at",
            "client_decision_at",
            "decision_reason",
            "conditions",
            "lines",
            "can_decide",
        )
        read_only_fields = fields

    def get_can_decide(self, quote):
        return quote.status == Quote.Status.SENT


class QuoteLineUpdateSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    quantity = serializers.IntegerField(min_value=1, max_value=100000)
    discount_pct = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=100
    )
    start_date = serializers.DateField(required=False, allow_null=True)
    end_date = serializers.DateField(required=False, allow_null=True)
    ad_break_id = serializers.UUIDField(required=False, allow_null=True)


class DirectQuoteLineSerializer(serializers.Serializer):
    """Ligne de la grille (``format_id`` + tranche + chaîne) ou ligne libre (désignation + prix)."""

    format_id = serializers.UUIDField(required=False, allow_null=True)
    daypart = serializers.CharField(max_length=20, required=False, allow_blank=True)
    channel = serializers.CharField(max_length=50, required=False, allow_blank=True)
    label = serializers.CharField(max_length=200, required=False, allow_blank=True)
    unit_price_ht = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=0, required=False, allow_null=True
    )
    quantity = serializers.IntegerField(min_value=1, max_value=100000)
    discount_pct = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=100, default=0
    )
    start_date = serializers.DateField(required=False, allow_null=True)
    end_date = serializers.DateField(required=False, allow_null=True)
    ad_break_id = serializers.UUIDField(required=False, allow_null=True)

    def validate(self, attrs):
        if not attrs.get("format_id"):
            if not (attrs.get("label") or "").strip() or attrs.get("unit_price_ht") is None:
                raise serializers.ValidationError(
                    "Choisissez un format de la grille, ou saisissez désignation et prix."
                )
            if attrs.get("channel") or attrs.get("daypart") or attrs.get("ad_break_id"):
                raise serializers.ValidationError(
                    "Une diffusion sur une chaîne ou tranche doit référencer un format de la grille tarifaire."
                )
        return attrs


class DirectQuoteSerializer(serializers.Serializer):
    client_id = serializers.UUIDField()
    subject = serializers.CharField(max_length=200)
    lines = DirectQuoteLineSerializer(many=True, allow_empty=False, max_length=200)
    tva_rate = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=100, required=False
    )
    validity_days = serializers.IntegerField(min_value=1, max_value=365, required=False)
    conditions = serializers.CharField(
        max_length=5000, required=False, allow_blank=True, allow_null=True
    )


class QuoteUpdateSerializer(serializers.Serializer):
    tva_rate = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=100, required=False
    )
    conditions = serializers.CharField(
        max_length=5000, required=False, allow_blank=True, allow_null=True
    )
    validity_days = serializers.IntegerField(min_value=1, max_value=365, required=False)
    lines = QuoteLineUpdateSerializer(many=True, required=False, max_length=200)

    def validate_lines(self, lines):
        ids = [line["id"] for line in lines]
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError("Ligne en double.")
        return lines


class QuoteDecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=("ACCEPT", "REFUSE"))
    reason = serializers.CharField(
        max_length=1000, required=False, allow_blank=True, allow_null=True
    )


class ScheduleLineSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    start_date = serializers.DateField(allow_null=True)
    end_date = serializers.DateField(allow_null=True)
    ad_break_id = serializers.UUIDField(allow_null=True)


class ScheduleSerializer(serializers.Serializer):
    lines = ScheduleLineSerializer(many=True, allow_empty=False)


class CancelOrderSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500, min_length=3)
