"""Espace client (R5, R6) : lien de connexion, périmètre des données, messagerie."""

import hashlib
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone

from billing.models import Invoice, Payment
from core.audit import write_audit
from crm.models import Client, Contact
from projects.models import Project
from quotes import notifications
from quotes.models import Message, Quote, QuoteRequest, TrackingToken
from quotes.services import MAX_TOKEN_LENGTH, hash_token

from .auth import LOGIN_TOKEN_MINUTES, SUBJECT

logger = logging.getLogger("gtvmediasales.portal")
MAX_ACTIVE_LINKS = 3  # liens non utilisés par entreprise sur 15 min : freine le bombardement d'une boîte


# ── connexion ────────────────────────────────────────────────────────────────

def clients_for_email(email: str) -> list[Client]:
    """Entreprises accessibles avec cette adresse : e-mail de facturation, ou contact d'un
    annonceur rattaché à la fiche entreprise."""
    email = email.strip()
    by_billing = Client.objects.filter(is_active=True, email__iexact=email)
    contact_clients = Contact.objects.filter(
        email__iexact=email, deleted_at__isnull=True, advertiser__client__isnull=False,
        advertiser__client__is_active=True,
    ).values_list("advertiser__client_id", flat=True)
    return list(Client.objects.filter(Q(pk__in=by_billing.values("pk")) | Q(pk__in=contact_clients)).order_by("name"))


def request_login_links(email: str, *, request) -> int:
    """Envoie un lien par entreprise trouvée. Ne révèle jamais si l'adresse est connue : la vue
    répond toujours la même chose. Retourne le nombre de liens envoyés (tests, journal)."""
    sent = 0
    now = timezone.now()
    for client in clients_for_email(email):
        active = TrackingToken.objects.filter(
            subject_type=SUBJECT, subject_id=client.id, revoked_at__isnull=True, expires_at__gt=now,
            # les liens longue durée joints aux devis et factures ne comptent pas
            expires_at__lte=now + timedelta(minutes=LOGIN_TOKEN_MINUTES),
        ).count()
        if active >= MAX_ACTIVE_LINKS:
            continue
        token = secrets.token_urlsafe(32)
        with transaction.atomic():
            TrackingToken.objects.create(
                token_hash=hash_token(token), subject_type=SUBJECT, subject_id=client.id,
                expires_at=now + timedelta(minutes=LOGIN_TOKEN_MINUTES),
            )
            notification = notifications.queue_notification(
                notifications.PORTAL_LOGIN, email.strip(),
                {"company": client.name, "ttl_minutes": LOGIN_TOKEN_MINUTES},
            )
            url = f"{settings.PUBLIC_SITE_URL}/espace-client/connexion/{token}"
            if settings.DEBUG:  # développement : aucun e-mail réel, le lien est affiché dans le terminal
                logger.warning("[DEV] Lien de connexion à l'espace client de %s : %s", client.name, url)
            transaction.on_commit(
                lambda n=notification.pk, u=url: notifications.deliver_in_background(n, lambda: {"login_url": u}))
            write_audit("PORTAL_LINK_SENT", entity="client", entity_id=client.id, request=request,
                        after={"email": email.strip()})
        sent += 1
    return sent


def request_passwords(email: str, *, request) -> int:
    """Envoie un mot de passe par entreprise trouvée. Comme pour les liens, la réponse de la vue
    ne dit jamais si l'adresse est connue. Le mot de passe n'est jamais écrit en base en clair."""
    from .access import issue_password  # import tardif : access importe ce module

    sent = 0
    for client in clients_for_email(email):
        with transaction.atomic():
            password = issue_password(client)
            if password is None:
                continue
            notification = notifications.queue_notification(
                notifications.PORTAL_PASSWORD, email.strip(), {"company": client.name})
            url = f"{settings.PUBLIC_SITE_URL}/espace-client/connexion"
            transaction.on_commit(lambda n=notification.pk, p=password, u=url: notifications.deliver_in_background(
                n, lambda: {"password": p, "login_page": u}))
            write_audit("PORTAL_PASSWORD_SENT", entity="client", entity_id=client.id, request=request,
                        after={"email": email.strip()})
        sent += 1
    return sent


def consume_login_token(token: str) -> Client | None:
    """Jeton valide → entreprise ; le jeton est révoqué (usage unique). Sinon ``None``."""
    if not token or len(token) > MAX_TOKEN_LENGTH:
        return None
    now = timezone.now()
    with transaction.atomic():
        tracking = (
            TrackingToken.objects.select_for_update()
            .filter(token_hash=hash_token(token), subject_type=SUBJECT, revoked_at__isnull=True, expires_at__gt=now)
            .first()
        )
        if tracking is None:
            return None
        client = Client.objects.filter(pk=tracking.subject_id, is_active=True).first()
        tracking.revoked_at = now
        tracking.last_used_at = now
        tracking.use_count += 1
        tracking.save(update_fields=["revoked_at", "last_used_at", "use_count"])
    return client


# ── périmètre ────────────────────────────────────────────────────────────────

def client_quotes(client: Client) -> QuerySet[Quote]:
    return (Quote.objects.filter(client=client, sent_at__isnull=False)
            .exclude(status=Quote.Status.DRAFT).select_related("project").prefetch_related("lines")
            .order_by("-sent_at"))


def client_invoices(client: Client) -> QuerySet[Invoice]:
    return (Invoice.objects.filter(client=client).select_related("quote", "original_invoice")
            .prefetch_related("lines", "credit_notes"))


def client_payments(client: Client) -> QuerySet[Payment]:
    return Payment.objects.filter(invoice__client=client).select_related("invoice")


def client_requests(client: Client) -> QuerySet[QuoteRequest]:
    return (QuoteRequest.objects.filter(deleted_at__isnull=True)
            .filter(Q(advertiser__client=client) | Q(project__client=client))
            .select_related("project").order_by("-submitted_at").distinct())


# ── mise à jour en direct ────────────────────────────────────────────────────

def _fingerprint(*querysets) -> str:
    rows = [sorted(str(row) for row in qs) for qs in querysets]
    return hashlib.sha256(repr(rows).encode()).hexdigest()[:16]


def updates_versions(client: Client) -> dict:
    """Empreintes de ce que voit le client : elles changent dès qu'une pièce ou un message arrive
    ou change d'état. L'espace client les interroge souvent, d'où des requêtes réduites au minimum."""
    return {
        "documents": _fingerprint(
            client_quotes(client).values_list("id", "status", "sent_at"),
            client_invoices(client).values_list("id", "status", "amount_paid", "sent_at"),
            client_payments(client).values_list("id", "status", "cancelled_at"),
            client_requests(client).values_list("id", "status", "submitted_at"),
        ),
        "messages": _fingerprint(thread(client, include_internal=False).values_list("id", flat=True)),
    }


# ── messagerie ───────────────────────────────────────────────────────────────

def thread(client: Client, *, include_internal: bool) -> QuerySet[Message]:
    qs = Message.objects.filter(client=client)
    if not include_internal:
        qs = qs.filter(is_internal=False)
    return qs.order_by("created_at")


def mark_read(client: Client, *, reader: str) -> None:
    """``reader='STAFF'`` lit les messages du client ; ``'CLIENT'`` ceux de GTV (hors notes)."""
    qs = Message.objects.filter(client=client, read_at__isnull=True)
    if reader == "STAFF":
        qs = qs.filter(author_type=Message.AuthorType.PROSPECT)
    else:
        qs = qs.filter(author_type=Message.AuthorType.SALES, is_internal=False)
    qs.update(read_at=timezone.now())


def _owners_emails(client: Client) -> list[str]:
    """Commercial responsable du client ; à défaut, tous les commerciaux actifs qui ont un
    projet ou un devis chez lui."""
    manager = client.account_manager
    if manager is not None and manager.is_active and manager.email:
        return [manager.email]
    emails: set[str] = set()
    for email in Project.objects.filter(
        client=client, owner__is_active=True
    ).exclude(owner__email="").values_list("owner__email", flat=True):
        emails.add(email)
    for email in Quote.objects.filter(
        client=client, created_by__isnull=False, created_by__is_active=True
    ).exclude(created_by__email="").values_list("created_by__email", flat=True):
        emails.add(email)
    return sorted(emails)


@transaction.atomic
def post_message(client: Client, body: str, *, author_type: str, user=None, is_internal: bool = False,
                 request=None) -> Message:
    message = Message.objects.create(
        client=client,
        author_type=author_type,
        author_id=user.id if user is not None else None,
        body=body.strip(),
        is_internal=is_internal and author_type == Message.AuthorType.SALES,
    )
    if author_type == Message.AuthorType.SALES and not message.is_internal and client.email:
        notification = notifications.queue_notification(notifications.NEW_MESSAGE, client.email,
                                                        {"company": client.name})
        url = f"{settings.PUBLIC_SITE_URL}/espace-client"
        transaction.on_commit(lambda: notifications.deliver_in_background(notification.pk, lambda: {"portal_url": url}))
    if author_type == Message.AuthorType.PROSPECT:
        for email in _owners_emails(client):
            notification = notifications.queue_notification(notifications.STAFF_NEW_MESSAGE, email,
                                                            {"company": client.name})
            transaction.on_commit(lambda n=notification.pk: notifications.deliver_in_background(n))
        write_audit("PORTAL_MESSAGE_SENT", entity="client", entity_id=client.id, request=request,
                    after={"message_id": str(message.id)})
    return message
