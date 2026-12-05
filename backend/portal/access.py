"""Numéro de connexion à l'espace client (en plus du lien e-mail à usage unique).

* À la soumission d'une demande de devis, l'entreprise du demandeur est créée (ou retrouvée par
  l'e-mail) et reçoit par e-mail un numéro de connexion ``GTV-XXXX-XXXX`` + un lien direct.
* Seul le hachage du numéro est stocké ; il n'est jamais écrit dans ``Notification.payload``.
* 5 échecs consécutifs verrouillent la connexion par numéro ou mot de passe 15 minutes (le lien
  e-mail reste possible).
* Mot de passe : généré à la demande et envoyé par e-mail, puis modifiable dans l'espace client.
  Un mot de passe généré n'annule pas l'actuel tant qu'il n'a pas servi : saisir l'adresse d'un
  tiers ne lui coupe donc pas l'accès.
"""

import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.utils import timezone

from crm.models import Advertiser, Client
from quotes.models import TrackingToken

from .auth import LOGIN_TOKEN_MINUTES, SUBJECT

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sans 0/O/1/I
MAX_FAILURES = 5
LOCK_MINUTES = 15
PASSWORD_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"
PASSWORD_LENGTH = 12
PENDING_HOURS = 24  # durée de vie d'un mot de passe généré et pas encore utilisé
RESEND_SECONDS = 60  # délai minimal entre deux envois pour une même entreprise


def normalize_code(code: str) -> str:
    value = "".join(ch for ch in (code or "").upper() if ch.isalnum())
    return value[3:] if value.startswith("GTV") and len(value) == 11 else value


def _new_code() -> str:
    raw = "".join(secrets.choice(ALPHABET) for _ in range(8))
    return f"GTV-{raw[:4]}-{raw[4:]}"


def issue_access_code(client: Client) -> str:
    """Génère un nouveau numéro (remplace l'ancien) et retourne sa valeur en clair."""
    code = _new_code()
    client.access_code_hash = make_password(normalize_code(code))
    client.access_failed_attempts = 0
    client.access_locked_until = None
    client.save(update_fields=["access_code_hash", "access_failed_attempts", "access_locked_until"])
    return code


def new_login_token(client: Client, minutes: int = LOGIN_TOKEN_MINUTES) -> str:
    from quotes.services import hash_token  # import tardif : évite un cycle quotes <-> portal

    token = secrets.token_urlsafe(32)
    TrackingToken.objects.create(
        token_hash=hash_token(token), subject_type=SUBJECT, subject_id=client.id,
        expires_at=timezone.now() + timedelta(minutes=minutes),
    )
    return token


def provision_for_request(advertiser: Advertiser, email: str) -> tuple[Client, str | None, str]:
    """Rattache l'annonceur à une fiche entreprise et prépare l'accès à l'espace client.

    La fiche n'est réutilisée que si l'e-mail ET le nom d'entreprise correspondent : une même
    adresse saisie pour une autre entreprise ouvre une fiche distincte, sinon devis et e-mails
    partiraient au nom de la première.

    Retourne ``(client, numéro_en_clair_ou_None, url_de_connexion)``. Le numéro n'est généré que
    si l'entreprise n'en a pas encore (un tiers ne peut pas réinitialiser le numéro d'un client
    existant en saisissant son adresse)."""
    email = email.strip()
    name = advertiser.company_name.strip()
    client = (Client.objects.filter(is_active=True, email__iexact=email, name__iexact=name[:150])
              .order_by("created_at").first())
    if client is None:
        client = Client.objects.create(
            name=name[:150], legal_name=name[:200], sector=advertiser.sector_code,
            city=advertiser.city, country=advertiser.country or "Gabon", email=email,
        )
    if advertiser.client_id != client.id:
        advertiser.client = client
        advertiser.save(update_fields=["client"])
    code = None if client.access_code_hash else issue_access_code(client)
    url = f"{settings.PUBLIC_SITE_URL}/espace-client/connexion/{new_login_token(client)}"
    return client, code, url


def login_with_code(email: str, code: str) -> Client | None:
    """E-mail + numéro corrects -> entreprise. Sinon ``None`` (même résultat dans tous les échecs)."""
    from .services import clients_for_email

    normalized = normalize_code(code)
    if not email or len(normalized) != 8:
        return None
    for client in clients_for_email(email):
        if not client.access_code_hash or is_locked(client):
            continue
        if check_password(normalized, client.access_code_hash):
            reset_failures(client)
            return client
        register_failure(client)
    return None


def is_locked(client: Client) -> bool:
    return bool(client.access_locked_until and client.access_locked_until > timezone.now())


def reset_failures(client: Client) -> None:
    if client.access_failed_attempts or client.access_locked_until:
        client.access_failed_attempts, client.access_locked_until = 0, None
        client.save(update_fields=["access_failed_attempts", "access_locked_until"])


def register_failure(client: Client) -> None:
    client.access_failed_attempts += 1
    if client.access_failed_attempts >= MAX_FAILURES:
        client.access_failed_attempts = 0
        client.access_locked_until = timezone.now() + timedelta(minutes=LOCK_MINUTES)
    client.save(update_fields=["access_failed_attempts", "access_locked_until"])


# ── mot de passe ─────────────────────────────────────────────────────────────

def issue_password(client: Client) -> str | None:
    """Génère un mot de passe à envoyer par e-mail. ``None`` si un envoi vient d'avoir lieu."""
    now = timezone.now()
    expires = client.pending_password_expires_at
    if expires and expires - timedelta(hours=PENDING_HOURS) > now - timedelta(seconds=RESEND_SECONDS):
        return None
    password = "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(PASSWORD_LENGTH))
    client.pending_password_hash = make_password(password)
    client.pending_password_expires_at = now + timedelta(hours=PENDING_HOURS)
    client.save(update_fields=["pending_password_hash", "pending_password_expires_at"])
    return password


def set_password(client: Client, password: str) -> None:
    client.password_hash = make_password(password)
    client.pending_password_hash = ""
    client.pending_password_expires_at = None
    client.access_failed_attempts, client.access_locked_until = 0, None
    client.save(update_fields=["password_hash", "pending_password_hash", "pending_password_expires_at",
                               "access_failed_attempts", "access_locked_until"])


def login_with_password(email: str, password: str) -> Client | None:
    """E-mail + mot de passe corrects -> entreprise. Sinon ``None``."""
    from .services import clients_for_email

    for client in clients_for_email(email):
        pending = client.pending_password_hash if (
            client.pending_password_expires_at and client.pending_password_expires_at > timezone.now()
        ) else ""
        if not (client.password_hash or pending) or is_locked(client):
            continue
        if pending and check_password(password, pending):
            set_password(client, password)  # le mot de passe reçu devient le mot de passe courant
            return client
        if client.password_hash and check_password(password, client.password_hash):
            reset_failures(client)
            return client
        register_failure(client)
    return None
