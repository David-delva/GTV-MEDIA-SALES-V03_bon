"""Espace client (R5, R6).

Connexion (sans session requise) :
    POST /api/portal/login-request   {email}  -> 202 toujours (n'indique pas si l'adresse est connue)
    POST /api/portal/login           {token}  -> ouvre la session de l'espace client
    POST /api/portal/password-request {email}  -> 202 toujours ; envoie un mot de passe par e-mail
    POST /api/portal/login-password   {email, password}
    POST /api/portal/logout                    -> 204

Espace (session client obligatoire, sinon 401) :
    GET   /api/portal/me                       entreprise + synthèse
    GET   /api/portal/updates                  empreintes pour la mise à jour en direct
    PATCH /api/portal/company                  coordonnées de facturation, consentement
    POST  /api/portal/password                 {currentPassword, newPassword} -> 204
    GET   /api/portal/quotes                   devis reçus
    GET   /api/portal/quotes/:id               détail
    POST  /api/portal/quotes/:id/decision      {decision: ACCEPT|REFUSE, reason}
    GET   /api/portal/quotes/:id/pdf
    GET   /api/portal/invoices                 factures et avoirs
    GET   /api/portal/invoices/:id/pdf
    POST  /api/portal/invoices/:id/pay         {method, transactionRef} règle le reste dû
    GET   /api/portal/payments                 paiements
    GET   /api/portal/payments/:id/receipt     reçu PDF
    GET   /api/portal/requests                 demandes de devis
    POST  /api/portal/requests                 nouvelle demande de devis depuis le catalogue
    GET   /api/portal/catalog                  grille tarifaire en vigueur
    GET   /api/portal/messages  /  POST        fil de discussion avec GTV

Côté GTV :
    GET   /api/messages/threads                fils de discussion (ADMIN, COMMERCIAL)
    GET   /api/clients/:id/messages  /  POST   fil d'une entreprise (+ notes internes)
"""

from decimal import Decimal

from django.contrib.auth.hashers import check_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Count, Max, Q, Sum
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from api.catalog import catalog_payload
from api.serializers import VisitorRequestSerializer
from billing import pdf
from billing import services as billing
from billing.models import Invoice, Payment
from billing.serializers import (
    ClientPaymentSerializer,
    PortalInvoiceSerializer,
    PortalPaymentSerializer,
    overdue_days,
)
from core.audit import write_audit
from core.drf.permissions import HasRole
from core.drf.throttling import PortalLoginThrottle
from core.errors import AppError
from crm.models import Client, Contact
from crm.serializers import ClientDetailSerializer, PortalCompanyUpdateSerializer
from crm.views import update_client
from quotes import sales
from quotes import services as quote_services
from quotes.models import Message, Quote
from quotes.serializers import PortalQuoteSerializer, QuoteDecisionSerializer
from quotes.views import pdf_response

from . import access, services
from .auth import IsPortalClient, PortalAuthentication, close_session, enforce_csrf, open_session


class PortalView(APIView):
    authentication_classes = [PortalAuthentication]
    permission_classes = [IsPortalClient]

    @property
    def client(self) -> Client:
        return self.request.user.client


class PublicPortalView(APIView):
    authentication_classes: list = []
    permission_classes = [AllowAny]


# ── connexion ────────────────────────────────────────────────────────────────

class LoginRequestSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=150)


class LoginSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=200)


class PortalLoginRequestView(PublicPortalView):
    throttle_classes = [PortalLoginThrottle]

    def post(self, request):
        serializer = LoginRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.request_login_links(serializer.validated_data["email"], request=request)
        return Response(
            {"message": "Si cette adresse est enregistrée chez GTV, un lien de connexion vient de lui être envoyé."},
            status=202,
        )


class PortalLoginView(PublicPortalView):
    throttle_classes = [PortalLoginThrottle]

    def post(self, request):
        enforce_csrf(request._request)  # pas de connexion forcée depuis un site tiers
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        client = services.consume_login_token(serializer.validated_data["token"])
        if client is None:
            raise AppError(400, "INVALID_LINK", "Ce lien de connexion est invalide, déjà utilisé ou expiré.")
        open_session(request._request, client)
        write_audit("PORTAL_LOGIN", entity="client", entity_id=client.id, request=request)
        return Response({"client": {"id": client.id, "name": client.name}})


class PortalPasswordRequestView(PublicPortalView):
    throttle_classes = [PortalLoginThrottle]

    def post(self, request):
        serializer = LoginRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.request_passwords(serializer.validated_data["email"], request=request)
        return Response(
            {"message": "Si cette adresse est enregistrée chez GTV, un mot de passe vient de lui être envoyé."},
            status=202,
        )


class PasswordLoginSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=150)
    password = serializers.CharField(max_length=128, trim_whitespace=False)


class PortalPasswordLoginView(PublicPortalView):
    throttle_classes = [PortalLoginThrottle]

    def post(self, request):
        enforce_csrf(request._request)
        serializer = PasswordLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        client = access.login_with_password(data["email"], data["password"].strip())
        if client is None:
            raise AppError(400, "INVALID_CREDENTIALS", "Adresse e-mail ou mot de passe incorrect.")
        open_session(request._request, client)
        write_audit("PORTAL_LOGIN", entity="client", entity_id=client.id, request=request,
                    after={"method": "password"})
        return Response({"client": {"id": client.id, "name": client.name}})


class PortalLogoutView(PublicPortalView):
    def post(self, request):
        close_session(request._request)
        return Response(status=204)


# ── synthèse et entreprise ───────────────────────────────────────────────────

def _summary(client: Client) -> dict:
    sales.expire_overdue_quotes()
    invoices = list(services.client_invoices(client).filter(
        kind=Invoice.Kind.INVOICE, status__in=(Invoice.Status.ISSUED, Invoice.Status.PARTIALLY_PAID)))
    return {
        "quotes_pending": services.client_quotes(client).filter(status=Quote.Status.SENT).count(),
        "invoices_unpaid": len(invoices),
        "balance_due": sum((i.balance_due for i in invoices), Decimal(0)),
        "invoices_overdue": sum(1 for i in invoices if overdue_days(i) > 0),
        "unread_messages": Message.objects.filter(client=client, author_type=Message.AuthorType.SALES,
                                                  is_internal=False, read_at__isnull=True).count(),
        "total_paid": services.client_payments(client).filter(
            status=Payment.Status.CONFIRMED, cancelled_at__isnull=True
        ).aggregate(s=Sum("amount"))["s"] or Decimal(0),
    }


class PortalMeView(PortalView):
    def get(self, request):
        manager = self.client.account_manager
        contact = ({"name": manager.name, "email": manager.email}
                   if manager is not None and manager.is_active else None)
        return Response({"client": ClientDetailSerializer(self.client).data, "summary": _summary(self.client),
                         "has_password": bool(self.client.password_hash), "preview": self.request.user.preview,
                         "account_manager": contact})


class PortalUpdatesView(PortalView):
    def get(self, request):
        return Response(services.updates_versions(self.client))


class PortalCompanyView(PortalView):
    def patch(self, request):
        serializer = PortalCompanyUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        client = update_client(self.client.id, serializer.validated_data, request=request,
                               action="CLIENT_UPDATED_BY_CLIENT")
        return Response(ClientDetailSerializer(client).data)


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(max_length=128, trim_whitespace=False, required=False,
                                             allow_blank=True)
    new_password = serializers.CharField(max_length=128, trim_whitespace=False)

    def validate_new_password(self, value):
        if value != value.strip():
            raise serializers.ValidationError("Le mot de passe ne doit pas commencer ou finir par une espace.")
        try:
            validate_password(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages)) from None
        return value


class PortalPasswordView(PortalView):
    """Définit ou modifie le mot de passe ; l'actuel est exigé s'il y en a un."""

    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        client = self.client
        if client.password_hash:
            if access.is_locked(client):
                raise AppError(429, "TOO_MANY_ATTEMPTS", "Trop de tentatives : réessayez dans 15 minutes.")
            if not check_password(data.get("current_password", ""), client.password_hash):
                access.register_failure(client)
                raise AppError(400, "WRONG_PASSWORD", "Le mot de passe actuel est incorrect.")
        access.set_password(client, data["new_password"])
        write_audit("PORTAL_PASSWORD_CHANGED", entity="client", entity_id=client.id, request=request)
        return Response(status=204)


# ── devis ────────────────────────────────────────────────────────────────────

class PortalQuoteListView(PortalView):
    def get(self, request):
        sales.expire_overdue_quotes()
        return Response(PortalQuoteSerializer(services.client_quotes(self.client), many=True).data)


class PortalQuoteDetailView(PortalView):
    def get(self, request, quote_id):
        sales.expire_overdue_quotes()
        quote = get_object_or_404(services.client_quotes(self.client), pk=quote_id)
        return Response(PortalQuoteSerializer(quote).data)


class PortalQuoteDecisionView(PortalView):
    def post(self, request, quote_id):
        serializer = QuoteDecisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        with transaction.atomic():
            quote = get_object_or_404(
                services.client_quotes(self.client).select_for_update(of=("self",)).select_related("project__owner"),
                pk=quote_id,
            )
            sales.apply_decision(quote, data["decision"], data.get("reason"), via=Quote.DecidedVia.PORTAL,
                                 request=request)
        return Response(PortalQuoteSerializer(get_object_or_404(services.client_quotes(self.client), pk=quote_id)).data)


class PortalQuotePdfView(PortalView):
    def get(self, request, quote_id):
        quote = get_object_or_404(services.client_quotes(self.client).select_related("client"), pk=quote_id)
        return pdf_response(pdf.quote_pdf(quote), f"{quote.reference}.pdf",
                            download=request.query_params.get("download") == "1")


# ── factures et paiements ────────────────────────────────────────────────────

class PortalInvoiceListView(PortalView):
    def get(self, request):
        return Response(PortalInvoiceSerializer(services.client_invoices(self.client), many=True).data)


class PortalInvoicePdfView(PortalView):
    def get(self, request, invoice_id):
        invoice = get_object_or_404(services.client_invoices(self.client), pk=invoice_id)
        return pdf_response(pdf.invoice_pdf(invoice), f"{invoice.reference}.pdf",
                            download=request.query_params.get("download") == "1")


class PortalInvoicePayView(PortalView):
    def post(self, request, invoice_id):
        serializer = ClientPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment = billing.pay_invoice_by_client(self.client, invoice_id, serializer.validated_data, request=request)
        invoice = services.client_invoices(self.client).get(pk=invoice_id)
        return Response({"invoice": PortalInvoiceSerializer(invoice).data,
                         "payment": PortalPaymentSerializer(payment).data}, status=201)


class PortalPaymentListView(PortalView):
    def get(self, request):
        return Response(PortalPaymentSerializer(services.client_payments(self.client), many=True).data)


class PortalReceiptView(PortalView):
    def get(self, request, payment_id):
        payment = get_object_or_404(
            services.client_payments(self.client).select_related("received_by").prefetch_related("invoice__payments"),
            pk=payment_id,
        )
        if payment.status == Payment.Status.PENDING:
            raise AppError(409, "PAYMENT_PENDING", "Le reçu officiel est disponible après validation par GTV.")
        return pdf_response(pdf.receipt_pdf(payment), f"{payment.reference}.pdf",
                            download=request.query_params.get("download") == "1")


class PortalRequestSerializer(VisitorRequestSerializer):
    contact = None  # coordonnées lues sur la fiche de l'entreprise connectée


def _portal_contact(client: Client) -> dict:
    last = (Contact.objects.filter(advertiser__client=client, deleted_at__isnull=True)
            .order_by("-created_at").first())
    email = client.email or (last.email if last else None)
    if not email:
        raise AppError(400, "EMAIL_REQUIRED", "Ajoutez une adresse e-mail dans « Mon entreprise ».")
    return {
        "company_name": client.name,
        "full_name": client.full_name or (last.full_name if last else client.name[:150]),
        "email": email,
        "phone": client.phone or (last.phone if last else None),
        "city": client.city,
        "consent_marketing": client.consent_marketing,
    }


class PortalCatalogView(PortalView):
    def get(self, request):
        return Response(catalog_payload())


class PortalRequestListView(PortalView):
    def get(self, request):
        return Response([
            {"reference": qr.reference, "status": qr.status, "status_label": qr.get_status_display(),
             "objective": qr.objective, "submitted_at": qr.submitted_at,
             "project_title": qr.project.title if qr.project_id else None}
            for qr in services.client_requests(self.client)
        ])

    def post(self, request):
        serializer = PortalRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = {**serializer.validated_data, "contact": _portal_contact(self.client)}
        with transaction.atomic():
            quote_request, _ = quote_services.create_visitor_request(data, client=self.client)
            write_audit("PORTAL_REQUEST_CREATED", entity="quote_request", entity_id=quote_request.id,
                        request=request, after={"reference": quote_request.reference, "client": self.client.name})
        return Response({"reference": quote_request.reference}, status=201)


# ── messagerie ───────────────────────────────────────────────────────────────

class MessageCreateSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=4000)

    def validate_body(self, value):
        if not value.strip():
            raise serializers.ValidationError("Le message est vide.")
        return value


class StaffMessageCreateSerializer(MessageCreateSerializer):
    is_internal = serializers.BooleanField(required=False, default=False)


def _author_names(messages) -> dict:
    ids = {m.author_id for m in messages if m.author_type == Message.AuthorType.SALES and m.author_id}
    return dict(User.objects.filter(pk__in=ids).values_list("id", "name"))


def _present(messages, client: Client, *, staff: bool) -> list[dict]:
    names = _author_names(messages)
    out = []
    for m in messages:
        if m.author_type == Message.AuthorType.PROSPECT:
            author = client.name
        elif m.author_type == Message.AuthorType.SALES:
            author = names.get(m.author_id, "GTV Media Sales") if staff else "GTV Media Sales"
        else:
            author = "Système"
        item = {"id": m.id, "author_type": m.author_type, "author_name": author, "body": m.body,
                "created_at": m.created_at, "read_at": m.read_at}
        if staff:
            item["is_internal"] = m.is_internal
        out.append(item)
    return out


class PortalMessagesView(PortalView):
    def get(self, request):
        messages = list(services.thread(self.client, include_internal=False))
        if not request.user.preview:  # l'aperçu d'un administrateur ne marque rien comme lu
            services.mark_read(self.client, reader="CLIENT")
        return Response(_present(messages, self.client, staff=False))

    def post(self, request):
        serializer = MessageCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        message = services.post_message(self.client, serializer.validated_data["body"],
                                        author_type=Message.AuthorType.PROSPECT, request=request)
        return Response(_present([message], self.client, staff=False)[0], status=201)


STAFF = HasRole("ADMIN", "COMMERCIAL")
READERS = HasRole("ADMIN", "COMMERCIAL", "DG")  # le DG consulte les fils sans rien modifier


class ClientPortalAccessView(APIView):
    """Un administrateur ouvre l'espace client d'une entreprise (consultation seule)."""

    permission_classes = [HasRole("ADMIN")]

    def post(self, request, client_id):
        client = get_object_or_404(Client, pk=client_id, is_active=True)
        open_session(request._request, client, preview=True)
        write_audit("PORTAL_PREVIEW_OPENED", entity="client", entity_id=client.id, user=request.user,
                    request=request, after={"name": client.name})
        return Response({"client_id": client.id, "name": client.name})


class MessageThreadsView(APIView):
    permission_classes = [READERS]

    def get(self, request):
        rows = (
            Message.objects.filter(client__isnull=False)
            .values("client_id", "client__name")
            .annotate(
                last_at=Max("created_at"),
                total=Count("id"),
                unread=Count("id", filter=Q(author_type=Message.AuthorType.PROSPECT, read_at__isnull=True)),
            )
            .order_by("-last_at")
        )
        return Response([
            {"client_id": r["client_id"], "client_name": r["client__name"], "last_at": r["last_at"],
             "total": r["total"], "unread": r["unread"]}
            for r in rows
        ])


class ClientMessagesView(APIView):
    def get_permissions(self):
        return [(READERS if self.request.method == "GET" else STAFF)()]

    def get(self, request, client_id):
        client = get_object_or_404(Client, pk=client_id)
        messages = list(services.thread(client, include_internal=True))
        if request.user.role != "DG":  # le DG lit sans rien modifier
            services.mark_read(client, reader="STAFF")
        return Response(_present(messages, client, staff=True))

    def post(self, request, client_id):
        client = get_object_or_404(Client, pk=client_id)
        serializer = StaffMessageCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        message = services.post_message(client, data["body"], author_type=Message.AuthorType.SALES,
                                        user=request.user, is_internal=data["is_internal"], request=request)
        return Response(_present([message], client, staff=True)[0], status=201)
