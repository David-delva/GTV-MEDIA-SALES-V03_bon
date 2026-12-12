"""Factures, avoirs, paiements (R3, R4) — entrées et sorties de l'API."""

from datetime import date
from decimal import Decimal

from django.utils import timezone
from rest_framework import serializers

from .models import Invoice, InvoiceLine, Payment


def overdue_days(invoice: Invoice, today: date | None = None) -> int:
    today = today or timezone.localdate()
    if invoice.kind != Invoice.Kind.INVOICE or invoice.status not in (
        Invoice.Status.ISSUED,
        Invoice.Status.PARTIALLY_PAID,
    ):
        return 0
    return max((today - invoice.due_date).days, 0)


class InvoiceLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceLine
        fields = ("id", "label", "quantity", "unit_price_ht", "discount_pct", "total_ht")
        read_only_fields = fields


class PaymentSerializer(serializers.ModelSerializer):
    invoice_id = serializers.UUIDField(read_only=True)
    invoice_reference = serializers.CharField(source="invoice.reference", read_only=True)
    client_id = serializers.UUIDField(source="invoice.client_id", read_only=True)
    client_name = serializers.CharField(source="invoice.client.name", read_only=True)
    method_label = serializers.CharField(source="get_method_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    received_by_name = serializers.CharField(source="received_by_label", read_only=True)
    validated_by_name = serializers.SerializerMethodField()
    cancelled_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = (
            "id",
            "reference",
            "invoice_id",
            "invoice_reference",
            "client_id",
            "client_name",
            "status",
            "status_label",
            "amount",
            "paid_on",
            "method",
            "method_label",
            "transaction_ref",
            "notes",
            "received_by_name",
            "validated_at",
            "validated_by_name",
            "created_at",
            "cancelled_at",
            "cancel_reason",
            "cancelled_by_name",
        )
        read_only_fields = fields

    def get_validated_by_name(self, payment):
        return payment.validated_by.name if payment.validated_by_id else None

    def get_cancelled_by_name(self, payment):
        return payment.cancelled_by.name if payment.cancelled_by_id else None


class PortalPaymentSerializer(serializers.ModelSerializer):
    invoice_id = serializers.UUIDField(read_only=True)
    invoice_reference = serializers.CharField(source="invoice.reference", read_only=True)
    method_label = serializers.CharField(source="get_method_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = Payment
        fields = (
            "id",
            "reference",
            "invoice_id",
            "invoice_reference",
            "status",
            "status_label",
            "amount",
            "paid_on",
            "method",
            "method_label",
            "transaction_ref",
            "validated_at",
            "cancelled_at",
            "created_at",
        )
        read_only_fields = fields


class InvoiceSerializer(serializers.ModelSerializer):
    client_id = serializers.UUIDField(read_only=True)
    client_name = serializers.CharField(source="client.name", read_only=True)
    quote_id = serializers.UUIDField(read_only=True, allow_null=True)
    quote_reference = serializers.SerializerMethodField()
    project_id = serializers.SerializerMethodField()
    original_invoice_id = serializers.UUIDField(read_only=True, allow_null=True)
    original_invoice_reference = serializers.SerializerMethodField()
    balance_due = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    days_overdue = serializers.SerializerMethodField()
    is_overdue = serializers.SerializerMethodField()
    created_by_name = serializers.CharField(source="created_by.name", read_only=True)

    class Meta:
        model = Invoice
        fields = (
            "id",
            "reference",
            "kind",
            "status",
            "client_id",
            "client_name",
            "quote_id",
            "quote_reference",
            "project_id",
            "original_invoice_id",
            "original_invoice_reference",
            "issue_date",
            "due_date",
            "currency",
            "total_ht",
            "tva_rate",
            "total_tva",
            "total_ttc",
            "amount_paid",
            "balance_due",
            "days_overdue",
            "is_overdue",
            "notes",
            "created_at",
            "sent_at",
            "created_by_name",
        )
        read_only_fields = fields

    def get_quote_reference(self, invoice):
        return invoice.quote.reference if invoice.quote_id else None

    def get_project_id(self, invoice):
        return invoice.quote.project_id if invoice.quote_id else None

    def get_original_invoice_reference(self, invoice):
        return invoice.original_invoice.reference if invoice.original_invoice_id else None

    def get_days_overdue(self, invoice):
        return overdue_days(invoice)

    def get_is_overdue(self, invoice):
        return overdue_days(invoice) > 0


class InvoiceDetailSerializer(InvoiceSerializer):
    lines = InvoiceLineSerializer(many=True, read_only=True)
    payments = PaymentSerializer(many=True, read_only=True)
    credit_notes = serializers.SerializerMethodField()

    class Meta(InvoiceSerializer.Meta):
        fields = (
            *InvoiceSerializer.Meta.fields,
            "billing_snapshot",
            "seller_snapshot",
            "lines",
            "payments",
            "credit_notes",
        )
        read_only_fields = fields

    def get_credit_notes(self, invoice):
        return [
            {
                "id": c.id,
                "reference": c.reference,
                "issue_date": c.issue_date,
                "total_ttc": c.total_ttc,
            }
            for c in invoice.credit_notes.all()
        ]


class PortalInvoiceSerializer(serializers.ModelSerializer):
    quote_reference = serializers.SerializerMethodField()
    original_invoice_reference = serializers.SerializerMethodField()
    balance_due = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    days_overdue = serializers.SerializerMethodField()
    lines = InvoiceLineSerializer(many=True, read_only=True)
    credit_reason = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = (
            "id",
            "reference",
            "kind",
            "status",
            "quote_reference",
            "original_invoice_reference",
            "issue_date",
            "due_date",
            "currency",
            "total_ht",
            "tva_rate",
            "total_tva",
            "total_ttc",
            "amount_paid",
            "balance_due",
            "days_overdue",
            "lines",
            "credit_reason",
            "created_at",
        )
        read_only_fields = fields

    def get_quote_reference(self, invoice):
        return invoice.quote.reference if invoice.quote_id else None

    def get_original_invoice_reference(self, invoice):
        return invoice.original_invoice.reference if invoice.original_invoice_id else None

    def get_days_overdue(self, invoice):
        return overdue_days(invoice)

    def get_credit_reason(self, invoice):
        """Motif d'un avoir (déjà imprimé sur son PDF) ; les notes des factures restent hors liste."""
        if invoice.kind != Invoice.Kind.CREDIT_NOTE:
            return None
        return (invoice.notes or "").removeprefix("Motif : ") or None


class InvoiceCreateSerializer(serializers.Serializer):
    notes = serializers.CharField(
        max_length=2000, required=False, allow_blank=True, allow_null=True
    )


class CreditNoteSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500, min_length=3)
    cancel_order = serializers.BooleanField(required=False, default=False)
    amount_ttc = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("0.01"), required=False, allow_null=True
    )


class PaymentCreateSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=1)
    paid_on = serializers.DateField()
    method = serializers.ChoiceField(choices=Payment.Method.choices)
    transaction_ref = serializers.CharField(
        max_length=100, required=False, allow_blank=True, allow_null=True
    )
    notes = serializers.CharField(max_length=500, required=False, allow_blank=True, allow_null=True)

    def validate(self, attrs):
        needs_ref = attrs["method"] in (
            Payment.Method.TRANSFER,
            Payment.Method.CHEQUE,
            Payment.Method.AIRTEL_MONEY,
            Payment.Method.MOOV_MONEY,
        )
        if needs_ref and not (attrs.get("transaction_ref") or "").strip():
            raise serializers.ValidationError(
                {
                    "transaction_ref": "Référence obligatoire pour ce mode de paiement (n° de chèque, de virement, de transaction)."
                }
            )
        return attrs


class ClientPaymentSerializer(serializers.Serializer):
    """Règlement déclaré par le client : mode, référence et montant (acompte ou solde)."""

    METHODS = (
        Payment.Method.TRANSFER,
        Payment.Method.AIRTEL_MONEY,
        Payment.Method.MOOV_MONEY,
        Payment.Method.CHEQUE,
    )

    method = serializers.ChoiceField(choices=[(m.value, m.label) for m in METHODS])
    transaction_ref = serializers.CharField(max_length=100)
    amount = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("1"), required=False, allow_null=True
    )


class PaymentCancelSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500, min_length=3)
