"""Factures, avoirs, paiements, reçus, paramètres de facturation (R3, R4).

POST  /api/quotes/:id/invoice              émet la facture d'un devis accepté (WRITERS)
GET   /api/invoices                        ?status=, ?kind=, ?overdue=1, ?clientId=, ?q=
GET   /api/invoices/:id                    détail + lignes + paiements
GET   /api/invoices/:id/pdf                PDF de la facture / de l'avoir
POST  /api/invoices/:id/credit-note        avoir total ou partiel (ADMIN)
POST  /api/invoices/:id/payments           régularisation d'un paiement (ADMIN)
GET   /api/payments                        paiements visibles (?clientId=)
GET   /api/payments/:id/receipt            reçu PDF (paiement validé uniquement)
POST  /api/payments/:id/confirm            valide un paiement déclaré par le client (ADMIN)
POST  /api/payments/:id/cancel             annule un paiement ou rejette une déclaration (ADMIN)
GET   /api/admin/billing-settings          paramètres (ADMIN)
PUT   /api/admin/billing-settings
"""

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core import settings_store
from core.audit import write_audit
from core.drf.permissions import HasRole
from core.errors import AppError
from core.models import Setting
from quotes.views import pdf_response

from . import pdf, services
from .models import Invoice, Payment
from .serializers import (
    CreditNoteSerializer,
    InvoiceCreateSerializer,
    InvoiceDetailSerializer,
    InvoiceSerializer,
    PaymentCancelSerializer,
    PaymentCreateSerializer,
    PaymentSerializer,
)

WRITERS = HasRole("ADMIN", "COMMERCIAL")
ADMIN = HasRole("ADMIN")


def _invoice_detail(user, invoice_id):
    qs = services.visible_invoices(user).prefetch_related(
        "lines",
        "credit_notes",
        "payments__received_by",
        "payments__validated_by",
        "payments__cancelled_by",
        "payments__invoice__client",
    )
    return get_object_or_404(qs, pk=invoice_id)


class QuoteInvoiceView(APIView):
    permission_classes = [WRITERS]

    def post(self, request, quote_id):
        serializer = InvoiceCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        invoice = services.create_invoice_from_quote(
            quote_id,
            user=request.user,
            request=request,
            notes=serializer.validated_data.get("notes"),
        )
        return Response(
            InvoiceDetailSerializer(_invoice_detail(request.user, invoice.id)).data, status=201
        )


class InvoiceListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = services.visible_invoices(request.user)
        params = request.query_params
        if params.get("status") in Invoice.Status.values:
            qs = qs.filter(status=params["status"])
        if params.get("kind") in Invoice.Kind.values:
            qs = qs.filter(kind=params["kind"])
        if params.get("overdue") == "1":
            qs = qs.filter(
                kind=Invoice.Kind.INVOICE,
                status__in=(Invoice.Status.ISSUED, Invoice.Status.PARTIALLY_PAID),
                due_date__lt=timezone.localdate(),
            )
        if params.get("unpaid") == "1":
            qs = qs.filter(
                kind=Invoice.Kind.INVOICE,
                status__in=(Invoice.Status.ISSUED, Invoice.Status.PARTIALLY_PAID),
            )
        if params.get("clientId"):
            qs = qs.filter(client_id=params["clientId"])
        search = (params.get("q") or "").strip()
        if search:
            qs = qs.filter(
                Q(reference__icontains=search)
                | Q(client__name__icontains=search)
                | Q(quote__reference__icontains=search)
            )
        return Response(InvoiceSerializer(qs[:500], many=True).data)


class InvoiceDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, invoice_id):
        return Response(InvoiceDetailSerializer(_invoice_detail(request.user, invoice_id)).data)


class InvoiceSendView(APIView):
    permission_classes = [WRITERS]

    def post(self, request, invoice_id):
        _, emailed = services.send_invoice(invoice_id, user=request.user, request=request)
        data = InvoiceDetailSerializer(_invoice_detail(request.user, invoice_id)).data
        return Response({**data, "email_sent": emailed})


class InvoicePdfView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, invoice_id):
        invoice = _invoice_detail(request.user, invoice_id)
        return pdf_response(
            pdf.invoice_pdf(invoice),
            f"{invoice.reference}.pdf",
            download=request.query_params.get("download") == "1",
        )


class CreditNoteView(APIView):
    permission_classes = [ADMIN]

    def post(self, request, invoice_id):
        serializer = CreditNoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        credit = services.create_credit_note(
            invoice_id,
            serializer.validated_data["reason"],
            user=request.user,
            request=request,
            cancel_order=serializer.validated_data["cancel_order"],
            amount_ttc=serializer.validated_data.get("amount_ttc"),
        )
        return Response(
            InvoiceDetailSerializer(_invoice_detail(request.user, credit.id)).data, status=201
        )


class InvoicePaymentsView(APIView):
    """Le règlement se fait par le client (``/portal/invoices/:id/pay``) ; cette route reste
    réservée à l'administrateur pour les régularisations (espèces, TPE, acompte)."""

    permission_classes = [ADMIN]

    def post(self, request, invoice_id):
        serializer = PaymentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment = services.record_payment(
            invoice_id, serializer.validated_data, user=request.user, request=request
        )
        return Response(
            PaymentSerializer(services.visible_payments(request.user).get(pk=payment.pk)).data,
            status=201,
        )


class PaymentListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = services.visible_payments(request.user)
        if request.query_params.get("clientId"):
            qs = qs.filter(invoice__client_id=request.query_params["clientId"])
        return Response(PaymentSerializer(qs[:500], many=True).data)


class PaymentReceiptView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, payment_id):
        payment = get_object_or_404(
            services.visible_payments(request.user).prefetch_related("invoice__payments"),
            pk=payment_id,
        )
        if payment.status == Payment.Status.PENDING:
            raise AppError(
                409, "PAYMENT_PENDING", "Le reçu officiel est généré après validation du paiement."
            )
        return pdf_response(
            pdf.receipt_pdf(payment),
            f"{payment.reference}.pdf",
            download=request.query_params.get("download") == "1",
        )


class PaymentConfirmView(APIView):
    permission_classes = [ADMIN]

    def post(self, request, payment_id):
        payment = services.confirm_payment(payment_id, user=request.user, request=request)
        return Response(
            PaymentSerializer(services.visible_payments(request.user).get(pk=payment.pk)).data
        )


class PaymentCancelView(APIView):
    permission_classes = [ADMIN]

    def post(self, request, payment_id):
        serializer = PaymentCancelSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment = services.cancel_payment(
            payment_id, serializer.validated_data["reason"], user=request.user, request=request
        )
        return Response(
            PaymentSerializer(services.visible_payments(request.user).get(pk=payment.pk)).data
        )


# ── paramètres de facturation ────────────────────────────────────────────────


class CompanyInfoSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=200)
    address = serializers.CharField(max_length=255, allow_blank=True)
    city = serializers.CharField(max_length=100, allow_blank=True)
    country = serializers.CharField(max_length=100, allow_blank=True)
    tax_id = serializers.CharField(max_length=50, allow_blank=True)
    rccm = serializers.CharField(max_length=50, allow_blank=True)
    phone = serializers.CharField(max_length=30, allow_blank=True)
    email = serializers.EmailField(max_length=150, allow_blank=True)
    bank_details = serializers.CharField(max_length=300, allow_blank=True)


class BillingSettingsSerializer(serializers.Serializer):
    tva_rate = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=0, max_value=100)
    payment_terms_days = serializers.IntegerField(min_value=0, max_value=365)
    quote_validity_days = serializers.IntegerField(min_value=1, max_value=365)
    quote_conditions = serializers.CharField(max_length=5000, allow_blank=True)
    invoice_footer = serializers.CharField(max_length=1000, allow_blank=True)
    company_info = CompanyInfoSerializer()
    required_billing_fields = serializers.ListField(
        child=serializers.ChoiceField(choices=list(settings_store.BILLING_REQUIRED_FIELD_LABELS)),
        required=False,
        allow_empty=False,
    )
    free_line_discount_max_pct = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=100, required=False
    )


def _current_billing_settings() -> dict:
    return {
        "tva_rate": settings_store.tva_rate(),
        "payment_terms_days": settings_store.payment_terms_days(),
        "quote_validity_days": settings_store.quote_validity_days(),
        "quote_conditions": settings_store.text_setting("quote_conditions"),
        "invoice_footer": settings_store.text_setting("invoice_footer"),
        "company_info": settings_store.company_info(),
        "required_billing_fields": settings_store.required_billing_fields(),
        "free_line_discount_max_pct": settings_store.free_line_discount_max_pct(),
    }


class BillingSettingsView(APIView):
    permission_classes = [ADMIN]

    def get(self, request):
        return Response(_current_billing_settings())

    def put(self, request):
        serializer = BillingSettingsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        before = _current_billing_settings()
        values = {
            "tva_rate": float(data["tva_rate"]),
            "payment_terms_days": data["payment_terms_days"],
            "quote_validity_days": data["quote_validity_days"],
            "quote_conditions": data["quote_conditions"].strip(),
            "invoice_footer": data["invoice_footer"].strip(),
            "company_info": {k: v.strip() for k, v in data["company_info"].items()},
        }
        if "required_billing_fields" in data:
            values["required_billing_fields"] = list(dict.fromkeys(data["required_billing_fields"]))
        if "free_line_discount_max_pct" in data:
            values["free_line_discount_max_pct"] = float(data["free_line_discount_max_pct"])
        with transaction.atomic():
            for key, value in values.items():
                Setting.objects.update_or_create(
                    key=key, defaults={"value": value, "updated_by": request.user}
                )
            write_audit(
                "BILLING_SETTINGS_UPDATED",
                entity="setting",
                user=request.user,
                request=request,
                before={
                    k: (str(v) if k in ("tva_rate", "free_line_discount_max_pct") else v)
                    for k, v in before.items()
                },
                after=values,
            )
        return Response(_current_billing_settings())


class TvaView(APIView):
    """Taux de TVA appliqué aux nouveaux devis (affiché dans le simulateur et les formulaires)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(
            {"tva_rate": settings_store.tva_rate(), "currency": settings_store.currency()}
        )
