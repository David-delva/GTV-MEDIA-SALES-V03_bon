"""Comptes de l'espace client : invitation, connexion, code e-mail, appareils, sessions.

Parcours de connexion :
1. ``authenticate(email, password)`` : identifiants vérifiés (temps constant, verrouillage) ;
2. appareil de confiance valide -> session ; sinon ``send_otp`` puis ``verify_otp`` ;
3. la session s'ouvre sur l'entreprise du compte.

Règle : une entreprise = un compte ; une adresse e-mail = un compte = une entreprise (contraintes en
base, ``invite`` et ``access_conflict``).

Aucun secret en clair : mots de passe hachés, jetons / codes / cookies d'appareil par empreinte.
"""

import hashlib
import hmac
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone

from core.audit import write_audit
from core.errors import AppError
from core.utils import get_client_ip
from crm.models import Client
from quotes import notifications

from .models import (
    ACTIVE_MEMBERSHIP,
    PortalDevice,
    PortalLoginEvent,
    PortalMembership,
    PortalOtp,
    PortalSession,
    PortalToken,
    PortalUser,
)

logger = logging.getLogger("gtvmediasales.portal")

INVITE_HOURS = 72
RESET_MINUTES = 60
OTP_MINUTES = 10
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_SECONDS = 60
DEVICE_DAYS = 30
MAX_FAILURES = 5
LOCK_MINUTES = 15
DEVICE_COOKIE = "gtv_portal_device"
# Hachage factice : une adresse inconnue coûte le même temps qu'un mot de passe faux.
_DUMMY_HASH = make_password("compte-inexistant-gtv")

Outcome = PortalLoginEvent.Outcome


# ── utilitaires ──────────────────────────────────────────────────────────────


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _otp_digest(user_id, code: str) -> str:
    return hmac.new(
        settings.SECRET_KEY.encode(), f"{user_id}:{code}".encode(), hashlib.sha256
    ).hexdigest()


def _portal_url(path: str = "") -> str:
    return f"{settings.PUBLIC_SITE_URL}/espace-client{path}"


def _user_agent(request) -> str:
    return (request.META.get("HTTP_USER_AGENT", "") if request is not None else "")[:300]


def device_label(user_agent: str) -> str:
    """Libellé lisible : « Chrome sur Windows »."""
    ua = user_agent.lower()
    browser = next(
        (
            name
            for key, name in (
                ("edg/", "Edge"),
                ("opr/", "Opera"),
                ("firefox", "Firefox"),
                ("chrome", "Chrome"),
                ("safari", "Safari"),
            )
            if key in ua
        ),
        "Navigateur",
    )
    system = next(
        (
            name
            for key, name in (
                ("android", "Android"),
                ("iphone", "iPhone"),
                ("ipad", "iPad"),
                ("windows", "Windows"),
                ("mac os", "macOS"),
                ("linux", "Linux"),
            )
            if key in ua
        ),
        "système inconnu",
    )
    return f"{browser} sur {system}"


def log_event(
    outcome: str, *, user: PortalUser | None = None, email: str = "", request=None
) -> None:
    PortalLoginEvent.objects.create(
        user=user,
        email_tried=(email or (user.email if user else ""))[:150],
        outcome=outcome,
        ip=get_client_ip(request) if request is not None else None,
        user_agent=_user_agent(request),
    )


def _send(template: str, user: PortalUser, payload: dict, extra=None) -> None:
    notification = notifications.queue_notification(
        template, user.email, {"full_name": user.full_name, **payload}
    )
    transaction.on_commit(
        lambda: notifications.deliver_in_background(
            notification.pk, (lambda: extra) if extra else None
        )
    )


def _dev_print(label: str, value: str) -> None:
    if settings.DEBUG:  # développement : aucun e-mail réel, la valeur est affichée dans le terminal
        logger.warning("[DEV] %s : %s", label, value)


def find_user(email: str) -> PortalUser | None:
    return PortalUser.objects.filter(email__iexact=(email or "").strip()).first()


def companies(user: PortalUser) -> list[Client]:
    """L'entreprise du compte (une au plus : une adresse e-mail = un compte = une entreprise)."""
    return list(
        Client.objects.filter(
            portal_memberships__user=user,
            portal_memberships__revoked_at__isnull=True,
            is_active=True,
        ).order_by("name")
    )


def account_of(client: Client) -> PortalMembership | None:
    """Le compte de l'entreprise (une entreprise = un seul compte)."""
    return (
        PortalMembership.objects.select_related("user")
        .filter(client=client, revoked_at__isnull=True)
        .first()
    )


def company_of(user: PortalUser) -> PortalMembership | None:
    """L'entreprise à laquelle cette adresse est rattachée (accès en cours)."""
    return (
        PortalMembership.objects.select_related("client")
        .filter(user=user, revoked_at__isnull=True)
        .first()
    )


def access_conflict(client: Client, email: str | None) -> str | None:
    """Pourquoi ``email`` ne peut pas être le compte de ``client`` (``None`` s'il le peut ou l'est déjà)."""
    if not email:
        return None
    email = email.strip().lower()
    current = account_of(client)
    if current is not None:
        if current.user.email.lower() == email:
            return None
        return (
            f"L'espace client de {client.name} est déjà rattaché à {current.user.email} : "
            f"{email} ne pourra pas s'y connecter (une entreprise = un compte)."
        )
    user = find_user(email)
    if user is None:
        return None
    if not user.is_active:
        return f"Le compte {email} est désactivé : aucun accès à l'espace client ne peut lui être ouvert."
    elsewhere = company_of(user)
    if elsewhere is not None and elsewhere.client_id != client.id:
        return (
            f"L'adresse {email} est déjà le compte de {elsewhere.client.name} (une adresse = un compte) : "
            f"indiquez une autre adresse pour {client.name}."
        )
    return None


def has_access(user: PortalUser, client_id) -> bool:
    return PortalMembership.objects.filter(
        ACTIVE_MEMBERSHIP, user=user, client_id=client_id
    ).exists()


def check_new_password(password: str, user: PortalUser) -> None:
    # validateurs Django : ressemblance (e-mail), longueur, mots courants, uniquement des chiffres
    try:
        validate_password(password, user=user)
    except DjangoValidationError as exc:
        raise AppError(400, "WEAK_PASSWORD", " ".join(exc.messages)) from None
    local = user.email.split("@")[0].lower()
    if len(local) >= 4 and local in password.lower():
        raise AppError(
            400, "WEAK_PASSWORD", "Le mot de passe ne doit pas contenir votre adresse e-mail."
        )


# ── jetons d'activation et de réinitialisation ───────────────────────────────


def _issue_token(user: PortalUser, purpose: str, minutes: int) -> str:
    PortalToken.objects.filter(user=user, purpose=purpose, used_at__isnull=True).update(
        used_at=timezone.now()
    )
    token = secrets.token_urlsafe(32)
    PortalToken.objects.create(
        user=user,
        purpose=purpose,
        token_hash=_digest(token),
        expires_at=timezone.now() + timedelta(minutes=minutes),
    )
    return token


def _consume_token(token: str, purpose: str) -> PortalUser:
    if not token or len(token) > 200:
        raise AppError(400, "INVALID_LINK", "Ce lien est invalide, déjà utilisé ou expiré.")
    row = (
        PortalToken.objects.select_for_update()
        .select_related("user")
        .filter(
            token_hash=_digest(token),
            purpose=purpose,
            used_at__isnull=True,
            expires_at__gt=timezone.now(),
        )
        .first()
    )
    if row is None or not row.user.is_active:
        raise AppError(400, "INVALID_LINK", "Ce lien est invalide, déjà utilisé ou expiré.")
    row.used_at = timezone.now()
    row.save(update_fields=["used_at"])
    return row.user


def peek_token(token: str, purpose: str) -> PortalUser | None:
    """Lecture sans consommation (page d'activation : afficher l'e-mail et le nom)."""
    if not token or len(token) > 200:
        return None
    row = (
        PortalToken.objects.select_related("user")
        .filter(
            token_hash=_digest(token),
            purpose=purpose,
            used_at__isnull=True,
            expires_at__gt=timezone.now(),
        )
        .first()
    )
    return row.user if row and row.user.is_active else None


def activation_url(user: PortalUser) -> str:
    token = _issue_token(user, PortalToken.Purpose.INVITE, INVITE_HOURS * 60)
    url = _portal_url(f"/activation/{token}")
    _dev_print(f"Lien d'activation de {user.email}", url)
    return url


# ── invitation et activation ─────────────────────────────────────────────────


@transaction.atomic
def invite(
    client: Client,
    email: str,
    full_name: str = "",
    *,
    staff=None,
    request=None,
    notify: bool = True,
) -> PortalUser:
    """Ouvre LE compte de l'entreprise (une entreprise = un compte, une adresse = une entreprise) ;
    crée la personne si besoin et lui envoie l'e-mail adapté."""
    email = email.strip().lower()
    Client.objects.select_for_update().filter(
        pk=client.pk
    ).first()  # deux invitations simultanées : une seule passe
    current = account_of(client)
    if current is not None and current.user.email.lower() != email:
        raise AppError(
            409,
            "CLIENT_HAS_ACCOUNT",
            f"{client.name} a déjà un compte ({current.user.email}) : une entreprise = un compte. "
            "Retirez cet accès pour en ouvrir un autre.",
        )
    user = find_user(email)
    if user is not None and not user.is_active:
        raise AppError(
            409, "PORTAL_USER_DISABLED", "Cette personne a été désactivée : contactez GTV."
        )
    if user is not None:
        elsewhere = company_of(user)
        if elsewhere is not None and elsewhere.client_id != client.id:
            raise AppError(
                409,
                "EMAIL_USED_ELSEWHERE",
                f"L'adresse {email} est déjà le compte de {elsewhere.client.name} : une adresse = un compte. "
                "Indiquez une autre adresse.",
            )
    if user is None:
        user = PortalUser.objects.create(email=email, full_name=full_name.strip())
    elif full_name.strip() and not user.full_name:
        user.full_name = full_name.strip()
        user.save(update_fields=["full_name"])
    membership, created = PortalMembership.objects.get_or_create(
        user=user, client=client, defaults={"invited_by_staff": staff}
    )
    if not created and membership.revoked_at is None and user.is_activated:
        raise AppError(409, "ALREADY_MEMBER", f"{user.display_name} a déjà accès à cet espace.")
    if not created and membership.revoked_at is not None:
        membership.revoked_at = None
        membership.invited_by_staff = staff
        membership.save(update_fields=["revoked_at", "invited_by_staff"])
    write_audit(
        "PORTAL_USER_INVITED",
        entity="client",
        entity_id=client.id,
        user=staff,
        request=request,
        after={"email": user.email},
    )
    if notify:
        inviter = staff.name if staff else "GTV Media Sales"
        if user.is_activated:
            _send(
                notifications.PORTAL_ACCESS_GRANTED,
                user,
                {"company": client.name, "by": inviter},
                {"login_url": _portal_url("/connexion")},
            )
        else:
            url = activation_url(user)
            _send(
                notifications.PORTAL_INVITE,
                user,
                {"company": client.name, "by": inviter, "hours": INVITE_HOURS},
                {"activation_url": url},
            )
    return user


def resend_invitation(user: PortalUser, client: Client) -> None:
    if user.is_activated:
        raise AppError(
            409,
            "ALREADY_ACTIVATED",
            "Ce compte est déjà activé : la personne peut utiliser « Mot de passe oublié ».",
        )
    url = activation_url(user)
    _send(
        notifications.PORTAL_INVITE,
        user,
        {"company": client.name, "by": "GTV Media Sales", "hours": INVITE_HOURS},
        {"activation_url": url},
    )


@transaction.atomic
def ensure_document_access(client: Client, email: str) -> str | None:
    """Destinataire d'un devis / d'une facture : lien d'activation à joindre s'il est (ou devient) le
    compte de l'entreprise sans l'avoir encore activé. Si l'entreprise a déjà un autre compte, ou si
    l'adresse est celle d'une autre entreprise, aucun accès n'est ouvert (``access_conflict``)."""
    if not email:
        return None
    Client.objects.select_for_update().filter(pk=client.pk).first()
    if access_conflict(client, email):
        return None
    current = account_of(client)
    if current is not None:  # c'est bien le compte de l'entreprise
        return None if current.user.is_activated else activation_url(current.user)
    user = find_user(email) or PortalUser.objects.create(email=email.strip().lower())
    membership, created = PortalMembership.objects.get_or_create(user=user, client=client)
    if not created and membership.revoked_at is not None:
        return None  # accès retiré par GTV : un envoi de document ne le rouvre pas
    return None if user.is_activated else activation_url(user)


@transaction.atomic
def activate(token: str, password: str, full_name: str, *, request=None) -> PortalUser:
    user = _consume_token(token, PortalToken.Purpose.INVITE)
    if full_name.strip():
        user.full_name = full_name.strip()[:150]
    check_new_password(password, user)
    _set_password(user, password)
    user.email_verified_at = user.email_verified_at or timezone.now()
    user.save(update_fields=["full_name", "email_verified_at"])
    log_event(Outcome.ACTIVATED, user=user, request=request)
    return user


# ── mot de passe ─────────────────────────────────────────────────────────────


def _set_password(user: PortalUser, password: str) -> None:
    user.password_hash = make_password(password)
    user.password_changed_at = timezone.now()
    user.failed_attempts, user.locked_until = 0, None
    user.save(
        update_fields=["password_hash", "password_changed_at", "failed_attempts", "locked_until"]
    )


def request_reset(email: str, *, request=None) -> None:
    """Toujours silencieux : la réponse ne dit pas si l'adresse existe."""
    user = find_user(email)
    if user is None or not user.is_active or not companies(user):
        log_event(Outcome.UNKNOWN, email=email, request=request)
        return
    recent = PortalToken.objects.filter(
        user=user,
        purpose=PortalToken.Purpose.RESET,
        created_at__gt=timezone.now() - timedelta(seconds=OTP_RESEND_SECONDS),
    )
    if recent.exists():
        return
    with transaction.atomic():
        token = _issue_token(user, PortalToken.Purpose.RESET, RESET_MINUTES)
        url = _portal_url(f"/mot-de-passe/{token}")
        _dev_print(f"Lien de réinitialisation de {user.email}", url)
        _send(notifications.PORTAL_RESET, user, {"minutes": RESET_MINUTES}, {"reset_url": url})


@transaction.atomic
def reset_password(token: str, password: str, *, request=None) -> PortalUser:
    user = _consume_token(token, PortalToken.Purpose.RESET)
    check_new_password(password, user)
    _set_password(user, password)
    user.email_verified_at = user.email_verified_at or timezone.now()
    user.save(update_fields=["email_verified_at"])
    revoke_sessions(user)
    revoke_devices(user)
    log_event(Outcome.PASSWORD_RESET, user=user, request=request)
    _send(notifications.PORTAL_PASSWORD_CHANGED, user, {}, {"login_url": _portal_url("/connexion")})
    return user


@transaction.atomic
def change_password(
    user: PortalUser, current: str, new: str, *, keep_session_id=None, request=None
) -> None:
    if not check_password(current or "", user.password_hash):
        raise AppError(400, "WRONG_PASSWORD", "Le mot de passe actuel est incorrect.")
    check_new_password(new, user)
    _set_password(user, new)
    revoke_sessions(user, except_id=keep_session_id)
    _send(notifications.PORTAL_PASSWORD_CHANGED, user, {}, {"login_url": _portal_url("/connexion")})
    write_audit("PORTAL_PASSWORD_CHANGED", entity="portal_user", entity_id=user.id, request=request)


# ── connexion ────────────────────────────────────────────────────────────────


def _is_locked(user: PortalUser) -> bool:
    return bool(user.locked_until and user.locked_until > timezone.now())


def authenticate(email: str, password: str, *, request=None) -> PortalUser:
    """Identifiants corrects -> la personne. Sinon une erreur unique, quel que soit le motif."""
    invalid = AppError(400, "INVALID_CREDENTIALS", "Adresse e-mail ou mot de passe incorrect.")
    user = find_user(email)
    if user is None or not user.password_hash:
        check_password(password, _DUMMY_HASH)
        log_event(Outcome.UNKNOWN, user=user, email=email, request=request)
        raise invalid
    if _is_locked(user):
        log_event(Outcome.LOCKED, user=user, request=request)
        raise AppError(
            429,
            "ACCOUNT_LOCKED",
            f"Trop de tentatives : réessayez dans {LOCK_MINUTES} minutes "
            "ou réinitialisez votre mot de passe.",
        )
    if not check_password(password, user.password_hash):
        user.failed_attempts += 1
        fields = ["failed_attempts"]
        if user.failed_attempts >= MAX_FAILURES:
            user.failed_attempts, user.locked_until = (
                0,
                timezone.now() + timedelta(minutes=LOCK_MINUTES),
            )
            fields.append("locked_until")
            _send(
                notifications.PORTAL_LOCKED,
                user,
                {"minutes": LOCK_MINUTES},
                {"reset_url": _portal_url("/connexion")},
            )
        user.save(update_fields=fields)
        log_event(Outcome.BAD_PASSWORD, user=user, request=request)
        raise invalid
    if not user.is_active or not companies(user):
        log_event(Outcome.INACTIVE, user=user, request=request)
        raise AppError(
            403,
            "PORTAL_ACCESS_DISABLED",
            "Votre accès à l'espace client est désactivé : contactez GTV.",
        )
    if user.failed_attempts:
        user.failed_attempts = 0
        user.save(update_fields=["failed_attempts"])
    return user


def send_otp(user: PortalUser, *, request=None, force: bool = False) -> bool:
    """Envoie un code ; ``False`` si un code vient d'être envoyé (moins de 60 s)."""
    now = timezone.now()
    last = (
        PortalOtp.objects.filter(user=user, consumed_at__isnull=True)
        .order_by("-created_at")
        .first()
    )
    if last and not force and last.created_at > now - timedelta(seconds=OTP_RESEND_SECONDS):
        return False
    with transaction.atomic():
        PortalOtp.objects.filter(user=user, consumed_at__isnull=True).update(consumed_at=now)
        code = f"{secrets.randbelow(10**6):06d}"
        PortalOtp.objects.create(
            user=user,
            code_hash=_otp_digest(user.id, code),
            expires_at=now + timedelta(minutes=OTP_MINUTES),
        )
        _dev_print(f"Code de connexion de {user.email}", code)
        _send(notifications.PORTAL_OTP, user, {"minutes": OTP_MINUTES}, {"code": code})
        log_event(Outcome.OTP_SENT, user=user, request=request)
    return True


def verify_otp(user: PortalUser, code: str, *, request=None) -> None:
    # L'erreur est levée hors de la transaction : l'essai raté doit rester compté.
    error = _check_otp(user, code, request=request)
    if error is not None:
        raise error


@transaction.atomic
def _check_otp(user: PortalUser, code: str, *, request=None) -> AppError | None:
    otp = (
        PortalOtp.objects.select_for_update()
        .filter(user=user, consumed_at__isnull=True, expires_at__gt=timezone.now())
        .order_by("-created_at")
        .first()
    )
    if otp is None:
        return AppError(400, "OTP_EXPIRED", "Ce code a expiré : demandez-en un nouveau.")
    if not hmac.compare_digest(otp.code_hash, _otp_digest(user.id, (code or "").strip())):
        otp.attempts += 1
        if otp.attempts >= OTP_MAX_ATTEMPTS:
            otp.consumed_at = timezone.now()
        otp.save(update_fields=["attempts", "consumed_at"])
        log_event(Outcome.OTP_FAILED, user=user, request=request)
        left = OTP_MAX_ATTEMPTS - otp.attempts
        if left <= 0:
            return AppError(400, "OTP_EXPIRED", "Trop d'essais : demandez un nouveau code.")
        return AppError(400, "INVALID_OTP", f"Code incorrect ({left} essai(s) restant(s)).")
    otp.consumed_at = timezone.now()
    otp.save(update_fields=["consumed_at"])
    if user.email_verified_at is None:
        user.email_verified_at = timezone.now()
        user.save(update_fields=["email_verified_at"])
    return None


# ── appareils de confiance ───────────────────────────────────────────────────


def trusted_device(user: PortalUser, cookie: str | None) -> PortalDevice | None:
    if not cookie or len(cookie) > 200:
        return None
    device = PortalDevice.objects.filter(
        user=user,
        token_hash=_digest(cookie),
        revoked_at__isnull=True,
        expires_at__gt=timezone.now(),
    ).first()
    if device:
        device.last_used_at = timezone.now()
        device.save(update_fields=["last_used_at"])
    return device


def remember_device(user: PortalUser, *, request=None) -> str:
    """Enregistre l'appareil et renvoie la valeur du cookie (secrète, jamais stockée)."""
    token = secrets.token_urlsafe(32)
    label = device_label(_user_agent(request))
    PortalDevice.objects.create(
        user=user,
        token_hash=_digest(token),
        label=label,
        last_used_at=timezone.now(),
        expires_at=timezone.now() + timedelta(days=DEVICE_DAYS),
    )
    log_event(Outcome.NEW_DEVICE, user=user, request=request)
    _send(
        notifications.PORTAL_NEW_DEVICE,
        user,
        {"device": label, "days": DEVICE_DAYS},
        {"account_url": _portal_url("?tab=compte")},
    )
    return token


def set_device_cookie(response, token: str) -> None:
    response.set_cookie(
        DEVICE_COOKIE,
        token,
        max_age=DEVICE_DAYS * 86400,
        httponly=True,
        samesite="Lax",
        secure=getattr(settings, "SESSION_COOKIE_SECURE", False),
        path="/",
    )


def revoke_devices(user: PortalUser, device_id=None) -> int:
    qs = PortalDevice.objects.filter(user=user, revoked_at__isnull=True)
    if device_id is not None:
        qs = qs.filter(pk=device_id)
    return qs.update(revoked_at=timezone.now())


# ── sessions ─────────────────────────────────────────────────────────────────


def start_session(user: PortalUser, client: Client, *, request) -> PortalSession:
    now = timezone.now()
    session = PortalSession.objects.create(
        user=user,
        client=client,
        ip=get_client_ip(request),
        user_agent=_user_agent(request),
        last_seen_at=now,
    )
    user.last_login_at = now
    user.save(update_fields=["last_login_at"])
    log_event(Outcome.SUCCESS, user=user, request=request)
    write_audit(
        "PORTAL_LOGIN",
        entity="client",
        entity_id=client.id,
        request=request,
        after={"portal_user": str(user.id)},
    )
    return session


def revoke_sessions(user: PortalUser, *, except_id=None, client: Client | None = None) -> int:
    qs = PortalSession.objects.filter(user=user, revoked_at__isnull=True)
    if except_id is not None:
        qs = qs.exclude(pk=except_id)
    if client is not None:
        qs = qs.filter(client=client)
    return qs.update(revoked_at=timezone.now())


# ── compte d'une entreprise (vue GTV) ─────────────────────────────────────────────────


def members(client: Client) -> list[dict]:
    rows = (
        PortalMembership.objects.filter(client=client)
        .select_related("user")
        .order_by("revoked_at", "user__full_name", "user__email")
    )
    now = timezone.now()
    result = []
    for m in rows:
        u = m.user
        status = (
            "REVOKED"
            if m.revoked_at or not u.is_active
            else "LOCKED"
            if u.locked_until and u.locked_until > now
            else "ACTIVE"
            if u.is_activated
            else "INVITED"
        )
        result.append(
            {
                "id": str(u.id),
                "email": u.email,
                "full_name": u.full_name,
                "phone": u.phone,
                "status": status,
                "last_login_at": u.last_login_at,
                "invited_at": m.created_at,
                "revoked_at": m.revoked_at,
            }
        )
    return result


@transaction.atomic
def revoke_member(client: Client, user_id, *, staff=None, request=None) -> None:
    """Retire le compte de l'entreprise (GTV) : l'entreprise peut ensuite recevoir un autre compte,
    et l'adresse être rattachée à une autre entreprise."""
    membership = (
        PortalMembership.objects.select_for_update()
        .select_related("user")
        .filter(client=client, user_id=user_id, revoked_at__isnull=True)
        .first()
    )
    if membership is None:
        raise AppError(404, "NOT_FOUND", "Accès introuvable.")
    membership.revoked_at = timezone.now()
    membership.save(update_fields=["revoked_at"])
    revoke_sessions(membership.user, client=client)
    write_audit(
        "PORTAL_USER_REVOKED",
        entity="client",
        entity_id=client.id,
        user=staff,
        request=request,
        after={"email": membership.user.email},
    )
