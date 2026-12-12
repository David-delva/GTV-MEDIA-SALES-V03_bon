"""Espace client (R5, R6).

Comptes de l'espace client (``portal.models.PortalUser``), distincts des comptes GTV ; services dans
``portal.accounts``. Une entreprise = un compte ; une adresse e-mail = un compte = une entreprise.

Connexion (sans session requise) :
    POST /api/portal/login                {email, password} -> {step: otp|done}
    POST /api/portal/otp/verify           {code, remember}  -> {step: done}
    POST /api/portal/otp/resend                             -> 204 (429 avant 60 s)
    GET  /api/portal/activate/:token      invitation valide ? / POST {password, fullName}
    POST /api/portal/password/forgot      {email}           -> 202 toujours
    POST /api/portal/password/reset/:token {password}
    POST /api/portal/logout                                 -> 204

Mon compte (personne connectée) :
    GET/PATCH /api/portal/account                profil, appareils, sessions, journal
    POST      /api/portal/account/password       {currentPassword, newPassword}
    DELETE    /api/portal/account/devices/:id    retirer un appareil de confiance
    POST      /api/portal/account/sessions       déconnecter les autres sessions
    DELETE    /api/portal/account/sessions/:id

Espace (session client obligatoire, sinon 401) :
    GET   /api/portal/me                       entreprise + synthèse
    GET   /api/portal/updates                  empreintes pour la mise à jour en direct
    PATCH /api/portal/company                  coordonnées de facturation, consentement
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
    GET   /api/clients/:id/portal-users  /  POST  le compte de l'entreprise (voir ``staff_views``)
"""

from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Count, Max, Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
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
from core.drf.throttling import PortalLoginThrottle, PortalOtpThrottle, PortalResetThrottle
from core.errors import AppError
from crm.models import Client, Contact
from crm.serializers import ClientDetailSerializer, PortalCompanyUpdateSerializer
from crm.views import update_client
from quotes import sales
from quotes import services as quote_services
from quotes.models import Message, Quote
from quotes.serializers import PortalQuoteSerializer, QuoteDecisionSerializer
from quotes.views import pdf_response

from . import accounts, services
from .auth import (
    IDLE_MINUTES,
    MAX_HOURS,
    IsPortalClient,
    IsPortalMember,
    PortalAuthentication,
    clear_pending,
    close_session,
    enforce_csrf,
    get_pending,
    open_preview,
    open_session,
    session_principal,
    set_pending,
)
from .models import PortalToken, PortalUser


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


def _safe_next(value: str) -> str:
    """Page à rouvrir après connexion : chemin interne de l'espace client, ou le parcours campagne."""
    value = (value or "").strip()
    if "//" in value:
        return ""
    return value if value.startswith("/espace-client") or value == "/campagne" else ""


def _after_auth(request, user, next_url: str = "") -> dict:
    """Identité prouvée : ouvre la session sur l'entreprise du compte (une seule)."""
    found = accounts.companies(user)
    clear_pending(request._request)
    if not found:  # accès retiré entre-temps
        raise AppError(
            403,
            "PORTAL_ACCESS_DISABLED",
            "Votre accès à l'espace client est désactivé : contactez GTV.",
        )
    portal_session = accounts.start_session(user, found[0], request=request)
    open_session(request._request, portal_session)
    return {
        "step": "done",
        "next": next_url,
        "client": {"id": str(found[0].id), "name": found[0].name},
    }


def _mask(email: str) -> str:
    local, _, domain = email.partition("@")
    return f"{local[:2]}{'•' * max(1, len(local) - 2)}@{domain}"


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=150)
    password = serializers.CharField(max_length=128, trim_whitespace=False)
    next = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class PortalLoginView(PublicPortalView):
    """Étape 1 : e-mail + mot de passe. Appareil de confiance -> session ; sinon code e-mail."""

    throttle_classes = [PortalLoginThrottle]

    def post(self, request):
        enforce_csrf(request._request)  # pas de connexion forcée depuis un site tiers
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        clear_pending(request._request)
        user = accounts.authenticate(data["email"], data["password"], request=request)
        next_url = _safe_next(data["next"])
        if accounts.trusted_device(user, request.COOKIES.get(accounts.DEVICE_COOKIE)):
            return Response(_after_auth(request, user, next_url))
        set_pending(request._request, user, "otp", next_url)
        accounts.send_otp(user, request=request, force=True)
        return Response(
            {"step": "otp", "email": _mask(user.email), "minutes": accounts.OTP_MINUTES}
        )


class OtpSerializer(serializers.Serializer):
    code = serializers.RegexField(
        r"^\s*\d{6}\s*$", error_messages={"invalid": "Saisissez les 6 chiffres reçus."}
    )
    remember = serializers.BooleanField(required=False, default=False)


def _pending_or_error(request, step: str):
    user, next_url = get_pending(request._request, step)
    if user is None:
        raise AppError(
            400, "LOGIN_EXPIRED", "La connexion a expiré : saisissez de nouveau vos identifiants."
        )
    return user, next_url


class PortalOtpVerifyView(PublicPortalView):
    """Étape 2 : code reçu par e-mail ; « se souvenir de cet appareil » pose le cookie."""

    throttle_classes = [PortalOtpThrottle]

    def post(self, request):
        enforce_csrf(request._request)
        serializer = OtpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user, next_url = _pending_or_error(request, "otp")
        accounts.verify_otp(user, serializer.validated_data["code"], request=request)
        device_token = (
            accounts.remember_device(user, request=request)
            if serializer.validated_data["remember"]
            else None
        )
        response = Response(_after_auth(request, user, next_url))
        if device_token:
            accounts.set_device_cookie(response, device_token)
        return response


class PortalOtpResendView(PublicPortalView):
    throttle_classes = [PortalOtpThrottle]

    def post(self, request):
        enforce_csrf(request._request)
        user, _ = _pending_or_error(request, "otp")
        if not accounts.send_otp(user, request=request):
            raise AppError(
                429,
                "OTP_TOO_SOON",
                f"Patientez {accounts.OTP_RESEND_SECONDS} secondes avant de redemander un code.",
            )
        return Response({"sent": True}, status=202)


class TokenPasswordSerializer(serializers.Serializer):
    password = serializers.CharField(max_length=128, trim_whitespace=False)
    full_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")


class PortalActivateView(PublicPortalView):
    """Lien d'invitation : la personne choisit son mot de passe ; son e-mail est alors vérifié."""

    throttle_classes = [PortalResetThrottle]

    def get(self, request, token):
        user = accounts.peek_token(token, PortalToken.Purpose.INVITE)
        if user is None:
            raise AppError(400, "INVALID_LINK", "Ce lien est invalide, déjà utilisé ou expiré.")
        company = accounts.companies(user)
        return Response(
            {
                "email": user.email,
                "full_name": user.full_name,
                "company": company[0].name if company else None,
            }
        )

    def post(self, request, token):
        enforce_csrf(request._request)
        serializer = TokenPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = accounts.activate(token, data["password"], data["full_name"], request=request)
        return Response(_after_auth(request, user))


class ForgotSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=150)


class PortalForgotPasswordView(PublicPortalView):
    throttle_classes = [PortalResetThrottle]

    def post(self, request):
        enforce_csrf(request._request)
        serializer = ForgotSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        accounts.request_reset(serializer.validated_data["email"], request=request)
        return Response(
            {
                "message": "Si cette adresse a un accès, un lien de réinitialisation vient de lui être envoyé."
            },
            status=202,
        )


class PortalResetPasswordView(PublicPortalView):
    throttle_classes = [PortalResetThrottle]

    def get(self, request, token):
        user = accounts.peek_token(token, PortalToken.Purpose.RESET)
        if user is None:
            raise AppError(400, "INVALID_LINK", "Ce lien est invalide, déjà utilisé ou expiré.")
        return Response({"email": user.email})

    def post(self, request, token):
        enforce_csrf(request._request)
        serializer = TokenPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        accounts.reset_password(token, serializer.validated_data["password"], request=request)
        return Response(status=204)


class PortalLogoutView(PublicPortalView):
    def post(self, request):
        principal = session_principal(request._request)
        if principal is not None and principal.portal_session is not None:
            principal.portal_session.revoked_at = timezone.now()
            principal.portal_session.save(update_fields=["revoked_at"])
        close_session(request._request)
        return Response(status=204)


# ── synthèse et entreprise ───────────────────────────────────────────────────


def _summary(client: Client) -> dict:
    sales.expire_overdue_quotes()
    invoices = list(
        services.client_invoices(client).filter(
            kind=Invoice.Kind.INVOICE,
            status__in=(Invoice.Status.ISSUED, Invoice.Status.PARTIALLY_PAID),
        )
    )
    return {
        "quotes_pending": services.client_quotes(client).filter(status=Quote.Status.SENT).count(),
        "invoices_unpaid": len(invoices),
        "balance_due": sum((i.balance_due for i in invoices), Decimal(0)),
        "invoices_overdue": sum(1 for i in invoices if overdue_days(i) > 0),
        "unread_messages": Message.objects.filter(
            client=client,
            author_type=Message.AuthorType.SALES,
            is_internal=False,
            read_at__isnull=True,
        ).count(),
        "total_paid": services.client_payments(client)
        .filter(status=Payment.Status.CONFIRMED, cancelled_at__isnull=True)
        .aggregate(s=Sum("amount"))["s"]
        or Decimal(0),
    }


class PortalMeView(PortalView):
    def get(self, request):
        manager = self.client.account_manager
        contact = (
            {"name": manager.name, "email": manager.email}
            if manager is not None and manager.is_active
            else None
        )
        person = request.user.portal_user
        return Response(
            {
                "client": ClientDetailSerializer(self.client).data,
                "summary": _summary(self.client),
                "preview": request.user.preview,
                "account_manager": contact,
                "user": (
                    {"id": str(person.id), "email": person.email, "full_name": person.full_name}
                    if person
                    else None
                ),
            }
        )


class PortalUpdatesView(PortalView):
    def get(self, request):
        return Response(services.updates_versions(self.client))


class PortalCompanyView(PortalView):
    def patch(self, request):
        serializer = PortalCompanyUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        client = update_client(
            self.client.id,
            serializer.validated_data,
            request=request,
            action="CLIENT_UPDATED_BY_CLIENT",
        )
        return Response(ClientDetailSerializer(client).data)


# ── mon compte (la personne connectée) ───────────────────────────────────────


class AccountView(PortalView):
    permission_classes = [IsPortalMember]

    @property
    def person(self):
        return self.request.user.portal_user


class AccountUpdateSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=150, required=False)
    phone = serializers.CharField(max_length=30, required=False, allow_blank=True)


class PortalAccountView(AccountView):
    def get(self, request):
        person, current = self.person, request.user.portal_session
        now = timezone.now()
        devices = person.devices.filter(revoked_at__isnull=True, expires_at__gt=now).order_by(
            "-last_used_at"
        )
        sessions = (
            person.sessions.filter(
                revoked_at__isnull=True,
                created_at__gt=now - timedelta(hours=MAX_HOURS),
                last_seen_at__gt=now - timedelta(minutes=IDLE_MINUTES),
            )
            .select_related("client")
            .order_by("-last_seen_at")
        )
        return Response(
            {
                "profile": {
                    "email": person.email,
                    "full_name": person.full_name,
                    "phone": person.phone,
                    "password_changed_at": person.password_changed_at,
                    "last_login_at": person.last_login_at,
                },
                "devices": [
                    {
                        "id": str(d.id),
                        "label": d.label,
                        "created_at": d.created_at,
                        "last_used_at": d.last_used_at,
                        "expires_at": d.expires_at,
                    }
                    for d in devices
                ],
                "sessions": [
                    {
                        "id": str(x.id),
                        "label": accounts.device_label(x.user_agent),
                        "ip": x.ip,
                        "company": x.client.name,
                        "created_at": x.created_at,
                        "last_seen_at": x.last_seen_at,
                        "current": x.id == current.id,
                    }
                    for x in sessions
                ],
                "events": [
                    {
                        "outcome": e.outcome,
                        "label": e.get_outcome_display(),
                        "ip": e.ip,
                        "device": accounts.device_label(e.user_agent),
                        "created_at": e.created_at,
                    }
                    for e in person.events.all()[:20]
                ],
            }
        )

    def patch(self, request):
        serializer = AccountUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        person = self.person
        for field, value in serializer.validated_data.items():
            setattr(person, field, value.strip())
        if not person.full_name:
            raise AppError(400, "VALIDATION_ERROR", "Indiquez votre nom.")
        person.save(update_fields=["full_name", "phone"])
        return Response(
            {"email": person.email, "full_name": person.full_name, "phone": person.phone}
        )


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(max_length=128, trim_whitespace=False)
    new_password = serializers.CharField(max_length=128, trim_whitespace=False)


class PortalPasswordView(AccountView):
    """Change le mot de passe ; les autres sessions de la personne sont fermées."""

    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        accounts.change_password(
            self.person,
            data["current_password"],
            data["new_password"],
            keep_session_id=request.user.portal_session.id,
            request=request,
        )
        return Response(status=204)


class PortalDeviceView(AccountView):
    def delete(self, request, device_id):
        if not accounts.revoke_devices(self.person, device_id):
            raise AppError(404, "NOT_FOUND", "Appareil introuvable.")
        return Response(status=204)


class PortalSessionsView(AccountView):
    """Ferme toutes les autres sessions (« déconnecter mes autres appareils »)."""

    def post(self, request):
        closed = accounts.revoke_sessions(self.person, except_id=request.user.portal_session.id)
        return Response({"closed": closed})


class PortalSessionView(AccountView):
    def delete(self, request, session_id):
        if str(session_id) == str(request.user.portal_session.id):
            raise AppError(
                400, "CURRENT_SESSION", "Utilisez « Se déconnecter » pour fermer cette session."
            )
        closed = self.person.sessions.filter(pk=session_id, revoked_at__isnull=True).update(
            revoked_at=timezone.now()
        )
        if not closed:
            raise AppError(404, "NOT_FOUND", "Session introuvable.")
        return Response(status=204)


def _record_person(action: str, entity_id, request, **details) -> None:
    """Qui, dans l'entreprise, a fait l'action (en plus de l'entreprise elle-même)."""
    person = request.user.portal_user
    write_audit(
        action,
        entity="portal_user",
        entity_id=person.id if person else None,
        request=request,
        after={
            "object": str(entity_id),
            "email": person.email if person else None,
            "name": person.full_name if person else None,
            **details,
        },
    )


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
                services.client_quotes(self.client)
                .select_for_update(of=("self",))
                .select_related("project__owner"),
                pk=quote_id,
            )
            sales.apply_decision(
                quote,
                data["decision"],
                data.get("reason"),
                via=Quote.DecidedVia.PORTAL,
                request=request,
            )
            _record_person("PORTAL_QUOTE_DECISION", quote.id, request, decision=data["decision"])
        return Response(
            PortalQuoteSerializer(
                get_object_or_404(services.client_quotes(self.client), pk=quote_id)
            ).data
        )


class PortalQuotePdfView(PortalView):
    def get(self, request, quote_id):
        quote = get_object_or_404(
            services.client_quotes(self.client).select_related("client"), pk=quote_id
        )
        return pdf_response(
            pdf.quote_pdf(quote),
            f"{quote.reference}.pdf",
            download=request.query_params.get("download") == "1",
        )


# ── factures et paiements ────────────────────────────────────────────────────


class PortalInvoiceListView(PortalView):
    def get(self, request):
        return Response(
            PortalInvoiceSerializer(services.client_invoices(self.client), many=True).data
        )


class PortalInvoicePdfView(PortalView):
    def get(self, request, invoice_id):
        invoice = get_object_or_404(services.client_invoices(self.client), pk=invoice_id)
        return pdf_response(
            pdf.invoice_pdf(invoice),
            f"{invoice.reference}.pdf",
            download=request.query_params.get("download") == "1",
        )


class PortalInvoicePayView(PortalView):
    def post(self, request, invoice_id):
        serializer = ClientPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment = billing.pay_invoice_by_client(
            self.client, invoice_id, serializer.validated_data, request=request
        )
        _record_person("PORTAL_PAYMENT_DECLARED", payment.id, request, invoice=str(invoice_id))
        invoice = services.client_invoices(self.client).get(pk=invoice_id)
        return Response(
            {
                "invoice": PortalInvoiceSerializer(invoice).data,
                "payment": PortalPaymentSerializer(payment).data,
            },
            status=201,
        )


class PortalPaymentListView(PortalView):
    def get(self, request):
        return Response(
            PortalPaymentSerializer(services.client_payments(self.client), many=True).data
        )


class PortalReceiptView(PortalView):
    def get(self, request, payment_id):
        payment = get_object_or_404(
            services.client_payments(self.client)
            .select_related("received_by")
            .prefetch_related("invoice__payments"),
            pk=payment_id,
        )
        if payment.status == Payment.Status.PENDING:
            raise AppError(
                409, "PAYMENT_PENDING", "Le reçu officiel est disponible après validation par GTV."
            )
        return pdf_response(
            pdf.receipt_pdf(payment),
            f"{payment.reference}.pdf",
            download=request.query_params.get("download") == "1",
        )


class PortalRequestSerializer(VisitorRequestSerializer):
    contact = None  # coordonnées : la personne connectée, puis la fiche de l'entreprise


def _portal_contact(client: Client, person=None) -> dict:
    """Le demandeur est la personne connectée ; la fiche de l'entreprise ne sert qu'en secours."""
    last = (
        Contact.objects.filter(advertiser__client=client, deleted_at__isnull=True)
        .order_by("-created_at")
        .first()
    )
    email = (person.email if person else None) or client.email or (last.email if last else None)
    if not email:
        raise AppError(400, "EMAIL_REQUIRED", "Ajoutez une adresse e-mail dans « Mon entreprise ».")
    return {
        "company_name": client.name,
        "full_name": (
            (person.full_name if person else "")
            or client.full_name
            or (last.full_name if last else client.name[:150])
        ),
        "email": email,
        "phone": (person.phone if person else None)
        or client.phone
        or (last.phone if last else None),
        "city": client.city,
        "consent_marketing": client.consent_marketing,
    }


class PortalCatalogView(PortalView):
    def get(self, request):
        return Response(catalog_payload())


class PortalRequestListView(PortalView):
    def get(self, request):
        return Response(
            [
                {
                    "reference": qr.reference,
                    "status": qr.status,
                    "status_label": qr.get_status_display(),
                    "objective": qr.objective,
                    "submitted_at": qr.submitted_at,
                    "project_title": qr.project.title if qr.project_id else None,
                }
                for qr in services.client_requests(self.client)
            ]
        )

    def post(self, request):
        serializer = PortalRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = {
            **serializer.validated_data,
            "contact": _portal_contact(self.client, request.user.portal_user),
        }
        with transaction.atomic():
            quote_request, _ = quote_services.create_visitor_request(data, client=self.client)
            write_audit(
                "PORTAL_REQUEST_CREATED",
                entity="quote_request",
                entity_id=quote_request.id,
                request=request,
                after={"reference": quote_request.reference, "client": self.client.name},
            )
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
    ids = {
        m.author_id for m in messages if m.author_type == Message.AuthorType.SALES and m.author_id
    }
    return dict(User.objects.filter(pk__in=ids).values_list("id", "name"))


def _client_author_names(messages) -> dict:
    ids = {
        m.author_id
        for m in messages
        if m.author_type == Message.AuthorType.PROSPECT and m.author_id
    }
    return {u.id: u.display_name for u in PortalUser.objects.filter(pk__in=ids)}


def _present(messages, client: Client, *, staff: bool) -> list[dict]:
    names = _author_names(messages)
    people = _client_author_names(messages)
    out = []
    for m in messages:
        if m.author_type == Message.AuthorType.PROSPECT:
            author = (
                f"{people[m.author_id]} ({client.name})" if m.author_id in people else client.name
            )
        elif m.author_type == Message.AuthorType.SALES:
            author = names.get(m.author_id, "GTV Media Sales") if staff else "GTV Media Sales"
        else:
            author = "Système"
        item = {
            "id": m.id,
            "author_type": m.author_type,
            "author_name": author,
            "body": m.body,
            "created_at": m.created_at,
            "read_at": m.read_at,
        }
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
        message = services.post_message(
            self.client,
            serializer.validated_data["body"],
            author_type=Message.AuthorType.PROSPECT,
            user=request.user.portal_user,
            request=request,
        )
        return Response(_present([message], self.client, staff=False)[0], status=201)


STAFF = HasRole("ADMIN", "COMMERCIAL")
READERS = HasRole("ADMIN", "COMMERCIAL", "DG")  # le DG consulte les fils sans rien modifier


class ClientPortalAccessView(APIView):
    """Un administrateur ouvre l'espace client d'une entreprise (consultation seule)."""

    permission_classes = [HasRole("ADMIN")]

    def post(self, request, client_id):
        client = get_object_or_404(Client, pk=client_id, is_active=True)
        open_preview(request._request, client)
        write_audit(
            "PORTAL_PREVIEW_OPENED",
            entity="client",
            entity_id=client.id,
            user=request.user,
            request=request,
            after={"name": client.name},
        )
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
                unread=Count(
                    "id", filter=Q(author_type=Message.AuthorType.PROSPECT, read_at__isnull=True)
                ),
            )
            .order_by("-last_at")
        )
        return Response(
            [
                {
                    "client_id": r["client_id"],
                    "client_name": r["client__name"],
                    "last_at": r["last_at"],
                    "total": r["total"],
                    "unread": r["unread"],
                }
                for r in rows
            ]
        )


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
        message = services.post_message(
            client,
            data["body"],
            author_type=Message.AuthorType.SALES,
            user=request.user,
            is_internal=data["is_internal"],
            request=request,
        )
        return Response(_present([message], client, staff=True)[0], status=201)
