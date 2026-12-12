"""Portefeuille clients : commercial responsable de chaque fiche client.

Seul point d'entrée pour changer ``Client.account_manager`` : chaque changement est historisé
(``ClientAssignment``), journalisé (audit) et notifié au nouveau responsable.

Règles :
- attribuer ou réattribuer : ADMIN ;
- « prendre en charge » un client sans responsable : le COMMERCIAL lui-même ;
- attribution automatique (création de fiche, conversion d'une demande, premier dossier) :
  seulement si le client n'a pas encore de responsable ;
- un responsable est un compte actif ADMIN ou COMMERCIAL.

Les droits sur les dossiers, devis et factures ne dépendent PAS du responsable du client.
"""

from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from accounts.models import Role, User
from core.audit import write_audit
from core.errors import AppError

from .models import Client, ClientAssignment

MANAGER_ROLES = (Role.ADMIN, Role.COMMERCIAL)
Source = ClientAssignment.Source


def _check_manager(user: User | None) -> None:
    if user is None:
        return
    if not user.is_active or user.role not in MANAGER_ROLES:
        raise AppError(400, "INVALID_ACCOUNT_MANAGER", "Choisissez un commercial actif.")


def _notify(template_code: str, user: User | None, payload: dict) -> None:
    if user is None or not user.email or not user.is_active:
        return
    from quotes import notifications  # import local : quotes dépend de crm

    notification = notifications.queue_notification(template_code, user.email, payload)
    url = f"{settings.PUBLIC_SITE_URL}/clients/{payload.get('client_id', '')}"
    transaction.on_commit(
        lambda: notifications.deliver_in_background(notification.pk, lambda: {"client_url": url})
    )


def _apply(
    client: Client,
    to_user: User | None,
    *,
    by: User | None,
    source: str,
    reason: str = "",
    request=None,
    notify: bool = True,
) -> bool:
    """Change le responsable d'un client déjà verrouillé. Renvoie ``False`` si rien ne change."""
    if client.account_manager_id == (to_user.id if to_user else None):
        return False
    previous_id = client.account_manager_id
    client.account_manager = to_user
    client.account_manager_since = timezone.now() if to_user else None
    client.save(update_fields=["account_manager", "account_manager_since", "updated_at"])
    ClientAssignment.objects.create(
        client=client,
        previous_id=previous_id,
        new=to_user,
        assigned_by=by,
        source=source,
        reason=(reason or "").strip()[:300],
    )
    write_audit(
        "CLIENT_ASSIGNED",
        entity="client",
        entity_id=client.id,
        user=by,
        request=request,
        before={"account_manager": str(previous_id) if previous_id else None},
        after={"account_manager": str(to_user.id) if to_user else None, "source": source},
    )
    if notify and to_user is not None and to_user != by:
        _notify(
            "staff_client_assigned",
            to_user,
            {"company": client.name, "client_id": str(client.id), "by": by.name if by else "GTV"},
        )
    return True


def assign_client(
    client_id, to_user: User | None, *, by: User, reason: str = "", request=None
) -> Client:
    """Attribution par un administrateur (``to_user=None`` : retirer le responsable)."""
    _check_manager(to_user)
    with transaction.atomic():
        client = get_object_or_404(Client.objects.select_for_update(), pk=client_id)
        _apply(client, to_user, by=by, source=Source.MANUAL, reason=reason, request=request)
    return client


def claim_client(client_id, *, user: User, request=None) -> Client:
    """Un commercial prend en charge un client qui n'a pas de responsable."""
    _check_manager(user)
    with transaction.atomic():
        client = get_object_or_404(Client.objects.select_for_update(), pk=client_id)
        if client.account_manager_id and client.account_manager_id != user.id:
            raise AppError(
                409, "CLIENT_ALREADY_ASSIGNED", "Ce client est déjà suivi par un autre commercial."
            )
        _apply(client, user, by=user, source=Source.CLAIM, request=request, notify=False)
    return client


def auto_assign(client: Client, user: User | None, *, request=None) -> bool:
    """Attribution silencieuse au premier commercial qui travaille le client."""
    if (
        user is None
        or client.account_manager_id
        or not user.is_active
        or user.role != Role.COMMERCIAL
    ):
        return False
    with transaction.atomic():
        locked = Client.objects.select_for_update().get(pk=client.pk)
        changed = False
        if locked.account_manager_id is None:
            changed = _apply(
                locked, user, by=None, source=Source.AUTO, request=request, notify=False
            )
    client.account_manager_id = locked.account_manager_id
    client.account_manager_since = locked.account_manager_since
    return changed


def bulk_reassign(
    from_user: User, to_user: User, *, by: User, client_ids=None, reason: str = "", request=None
) -> int:
    """Transfère les clients de ``from_user`` (tous, ou ceux de ``client_ids``) vers ``to_user``."""
    _check_manager(to_user)
    if from_user.id == to_user.id:
        raise AppError(
            400, "SAME_ACCOUNT_MANAGER", "Choisissez un autre commercial que le responsable actuel."
        )
    with transaction.atomic():
        qs = Client.objects.select_for_update().filter(account_manager=from_user)
        if client_ids is not None:
            qs = qs.filter(pk__in=list(client_ids))
        clients = list(qs.order_by("name"))
        for client in clients:
            _apply(
                client,
                to_user,
                by=by,
                source=Source.BULK,
                reason=reason,
                request=request,
                notify=False,
            )
        if clients:
            _notify(
                "staff_clients_reassigned",
                to_user,
                {"count": len(clients), "from": from_user.name, "by": by.name, "client_id": ""},
            )
    return len(clients)


def notify_foreign_project(project) -> None:
    """Prévient le responsable du client quand un collègue ouvre un dossier chez lui."""
    client = project.client
    manager = client.account_manager
    if manager is None or manager.id == project.owner_id or not manager.is_active:
        return
    _notify(
        "staff_foreign_project",
        manager,
        {
            "company": client.name,
            "client_id": str(client.id),
            "reference": project.reference,
            "title": project.title,
            "by": project.owner.name,
        },
    )


def managed_client_count(user: User) -> int:
    return Client.objects.filter(account_manager=user).count()
