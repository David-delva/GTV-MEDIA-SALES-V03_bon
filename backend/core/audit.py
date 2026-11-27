# backend/core/audit.py
"""Écriture dans le journal d'audit inaltérable (``core.AuditLog``)."""

import logging
import uuid
from typing import Any

from django.db import transaction

from .models import AuditLog
from .utils import get_client_ip

logger = logging.getLogger("gtvmediasales.audit")


def write_audit(
    action: str,
    *,
    entity: str,
    user=None,
    entity_id: uuid.UUID | None = None,
    request=None,
    before: Any = None,
    after: Any = None,
) -> None:
    """Ajoute une ligne d'audit. Un échec d'écriture est journalisé mais ne lève JAMAIS
    d'exception : la journalisation ne doit pas faire échouer l'action métier (ex. connexion).
    """
    try:
        meta = request.META if request is not None else {}
        with transaction.atomic():  # savepoint : une erreur SQL n'abîme pas la transaction parente
            AuditLog.objects.create(
                user=user if getattr(user, "is_authenticated", False) else None,
                action=action,
                entity=entity,
                entity_id=entity_id,
                before=before,
                after=after,
                ip=get_client_ip(request) if request is not None else None,
                user_agent=(meta.get("HTTP_USER_AGENT", "")[:500] or None),
            )
    except Exception:
        logger.exception("Écriture dans audit_log impossible (action=%s)", action)
