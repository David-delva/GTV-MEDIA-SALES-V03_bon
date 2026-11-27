# backend/quotes/notifications.py
"""File d'envoi ``core.Notification`` + transport e-mail (tâche L8).

Transport : le backend e-mail de Django (console en dev ; SMTP en production = question Q7, à
régler dans ``settings/prod.py``). Un échec d'envoi est enregistré (statut ``FAILED`` + erreur)
et n'interrompt JAMAIS l'action métier qui l'a déclenché.

Sécurité : le jeton de suivi n'est stocké nulle part en clair. L'URL qui le contient n'est donc
PAS dans ``Notification.payload`` : elle est passée en mémoire (``extra``) au moment de l'envoi.
"""

import logging
from datetime import datetime
from typing import Any

from django.core.mail import send_mail
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.formats import date_format

from core.models import Notification

logger = logging.getLogger("gtvmediasales.notifications")

RECEIVED = "visitor_request_received"
EXPIRY_REMINDER = "tracking_expiry_reminder"


def _fmt_date(iso: str) -> str:
    value: datetime | None = parse_datetime(iso)
    return date_format(timezone.localtime(value), "j F Y") if value else iso


def render(template_code: str, payload: dict[str, Any], extra: dict[str, Any]) -> tuple[str, str]:
    name, ref = payload.get("full_name", ""), payload.get("reference", "")
    if template_code == RECEIVED:
        lines = [
            f"Bonjour {name},",
            "",
            f"GTV Media Sales a bien reçu votre demande de devis, référence {ref}.",
            "Notre équipe commerciale va l'étudier et vous recontactera.",
        ]
        if extra.get("tracking_url"):
            lines += ["", f"Suivez l'avancement de votre demande : {extra['tracking_url']}",
                      "Ce lien est personnel : ne le partagez pas."]
        return f"Votre demande {ref} a bien été reçue", "\n".join(lines + ["", "L'équipe GTV Media Sales"])
    if template_code == EXPIRY_REMINDER:
        lines = [
            f"Bonjour {name},",
            "",
            f"Le lien de suivi de votre demande {ref} expire le {_fmt_date(payload['expires_at'])}.",
            "Passé cette date, vous ne pourrez plus consulter l'avancement en ligne ;"
            " votre demande reste traitée par notre équipe.",
            f"Pour obtenir un nouvel accès, contactez-nous en rappelant la référence {ref}.",
            "",
            "L'équipe GTV Media Sales",
        ]
        return f"Votre lien de suivi {ref} expire bientôt", "\n".join(lines)
    raise ValueError(f"Modèle de notification inconnu : {template_code}")


def queue_notification(
    template_code: str, recipient: str, payload: dict[str, Any],
    channel: str = Notification.Channel.EMAIL,
) -> Notification:
    return Notification.objects.create(
        channel=channel, template_code=template_code, recipient=recipient, payload=payload
    )


def deliver(notification_id, extra: dict[str, Any] | None = None) -> None:
    """Envoie une notification en attente. Ne lève jamais : l'erreur est consignée sur la ligne."""
    notification = Notification.objects.filter(
        pk=notification_id, status=Notification.Status.PENDING
    ).first()
    if notification is None:
        return
    try:
        subject, body = render(notification.template_code, notification.payload, extra or {})
        send_mail(subject, body, None, [notification.recipient], fail_silently=False)
    except Exception as exc:  # noqa: BLE001 — l'envoi ne doit jamais casser l'appelant
        logger.warning("Envoi de la notification %s impossible", notification.pk, exc_info=True)
        notification.status = Notification.Status.FAILED
        notification.error = f"{type(exc).__name__}: {exc}"[:1000]
    else:
        notification.status = Notification.Status.SENT
        notification.sent_at = timezone.now()
    notification.save(update_fields=["status", "sent_at", "error"])
