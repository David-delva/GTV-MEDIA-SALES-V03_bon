# backend/quotes/notifications.py
"""File d'envoi ``core.Notification`` + transport e-mail (tâche L8).

Transport : le backend e-mail de Django (console en dev ; SMTP en production = question Q7, à
régler dans ``settings/prod.py``). Un échec d'envoi est enregistré (statut ``FAILED`` + erreur)
et n'interrompt JAMAIS l'action métier qui l'a déclenché.

Sécurité : le jeton de suivi n'est stocké nulle part en clair. L'URL qui le contient n'est donc
PAS dans ``Notification.payload`` : elle est passée en mémoire (``extra``) au moment de l'envoi.
"""

import logging
import re
import threading
from datetime import datetime
from typing import Any

from django.conf import settings
from django.core.mail import EmailMultiAlternatives, send_mail
from django.db import connection
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.formats import date_format
from django.utils.html import escape

from core.models import Notification

logger = logging.getLogger("gtvmediasales.notifications")

RECEIVED = "visitor_request_received"
EXPIRY_REMINDER = "tracking_expiry_reminder"
# Vente et espace client (partie R)
# Comptes de l'espace client (portal.accounts)
PORTAL_INVITE = "portal_invite"
PORTAL_ACCESS_GRANTED = "portal_access_granted"
PORTAL_OTP = "portal_otp"
PORTAL_RESET = "portal_reset"
PORTAL_PASSWORD_CHANGED = "portal_password_changed"
PORTAL_NEW_DEVICE = "portal_new_device"
PORTAL_LOCKED = "portal_locked"
QUOTE_SENT = "quote_sent"
INVOICE_ISSUED = "invoice_issued"
CREDIT_NOTE_ISSUED = "credit_note_issued"
PAYMENT_RECEIVED = "payment_received"
NEW_MESSAGE = "portal_new_message"
STAFF_QUOTE_DECISION = "staff_quote_decision"
STAFF_NEW_MESSAGE = "staff_new_message"
STAFF_CLIENT_PAYMENT = "staff_client_payment"
# Portefeuille clients (crm.assignment)
STAFF_CLIENT_ASSIGNED = "staff_client_assigned"
STAFF_CLIENTS_REASSIGNED = "staff_clients_reassigned"
STAFF_FOREIGN_PROJECT = "staff_foreign_project"

SIGNATURE = ["", "L'équipe GTV Media Sales"]


def _money(value: Any) -> str:
    try:
        return f"{float(value):,.0f}".replace(",", " ") + " FCFA"
    except TypeError, ValueError:
        return str(value)


def _portal(extra: dict[str, Any]) -> list[str]:
    """Liens joints aux documents : le document dans l'espace client (connexion exigée) et, pour
    un destinataire qui n'a pas encore de compte, le lien d'activation."""
    lines = []
    if extra.get("activation_url"):
        lines += [
            "",
            "Créez votre accès à l'espace client GTV Media Sales (lien personnel, valable "
            f"{extra.get('activation_hours', 72)} heures) :",
            extra["activation_url"],
        ]
    if extra.get("document_url"):
        lines += ["", f"Consulter ce document dans votre espace client : {extra['document_url']}"]
    elif extra.get("portal_url"):
        lines += ["", f"Retrouvez vos documents dans votre espace client : {extra['portal_url']}"]
    return lines


def html_body(text: str) -> str:
    """Version HTML du message : les adresses deviennent des liens cliquables, y compris celles
    que les messageries ne reconnaissent pas en texte brut (``http://localhost:5173/...``)."""
    linked = re.sub(r"(https?://[^\s<]+)", r'<a href="\1">\1</a>', escape(text))
    content = linked.replace("\n", "<br>")
    return (
        f'<div style="font-family:Arial,sans-serif;font-size:14px;line-height:1.6">{content}</div>'
    )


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
        if payload.get("from_portal"):
            lines += ["", "Elle apparaît aussi dans « Demandes » de votre espace client."]
        else:
            lines += [
                "",
                "Dès qu'un commercial prend en charge votre demande, vous recevrez une invitation "
                "pour créer votre accès à l'espace client et y suivre vos devis et factures.",
            ]
        if extra.get("tracking_url"):
            lines += [
                "",
                f"Suivez l'avancement de votre demande : {extra['tracking_url']}",
                "Ce lien est personnel : ne le partagez pas.",
            ]
        return f"Votre demande {ref} a bien été reçue", "\n".join(
            lines + ["", "L'équipe GTV Media Sales"]
        )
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
    company = payload.get("company", "")
    hello = f"Bonjour {payload.get('full_name') or ''},".replace(" ,", ",")
    if template_code == PORTAL_INVITE:
        lines = [
            hello,
            "",
            f"{payload.get('by', 'GTV Media Sales')} vous invite à rejoindre l'espace client GTV Media Sales"
            f" de {company} : devis, factures, paiements et échanges avec notre équipe.",
            "",
            f"Choisissez votre mot de passe pour activer votre accès (lien valable {payload.get('hours', 72)} heures) :",
            extra.get("activation_url", "(lien indisponible)"),
            "",
            "Si vous n'attendiez pas cette invitation, ignorez ce message.",
        ]
        return f"Invitation à l'espace client de {company}", "\n".join(lines + SIGNATURE)
    if template_code == PORTAL_ACCESS_GRANTED:
        lines = [
            hello,
            "",
            f"{payload.get('by', 'GTV Media Sales')} vous a donné accès à l'espace client de {company}.",
            "Connectez-vous avec votre adresse e-mail et votre mot de passe habituels :",
            extra.get("login_url", ""),
        ]
        return f"Nouvel accès : {company}", "\n".join(lines + SIGNATURE)
    if template_code == PORTAL_OTP:
        lines = [
            hello,
            "",
            "Votre code de connexion à l'espace client GTV Media Sales :",
            "",
            f"    {extra.get('code', '(code indisponible)')}",
            "",
            f"Il est valable {payload.get('minutes', 10)} minutes. Ne le communiquez à personne : "
            "GTV ne vous le demandera jamais.",
            "Si vous n'essayez pas de vous connecter, changez votre mot de passe.",
        ]
        return "Votre code de connexion GTV Media Sales", "\n".join(lines + SIGNATURE)
    if template_code == PORTAL_RESET:
        lines = [
            hello,
            "",
            "Pour choisir un nouveau mot de passe, ouvrez ce lien "
            f"(valable {payload.get('minutes', 60)} minutes, usage unique) :",
            extra.get("reset_url", "(lien indisponible)"),
            "",
            "Si vous n'êtes pas à l'origine de cette demande, ignorez ce message : votre mot de passe ne change pas.",
        ]
        return "Réinitialisation de votre mot de passe", "\n".join(lines + SIGNATURE)
    if template_code == PORTAL_PASSWORD_CHANGED:
        lines = [
            hello,
            "",
            "Le mot de passe de votre espace client GTV Media Sales vient d'être modifié.",
            "Si vous n'êtes pas à l'origine de ce changement, réinitialisez-le immédiatement :",
            extra.get("login_url", ""),
        ]
        return "Votre mot de passe a été modifié", "\n".join(lines + SIGNATURE)
    if template_code == PORTAL_NEW_DEVICE:
        lines = [
            hello,
            "",
            f"Un nouvel appareil ({payload.get('device', 'navigateur')}) a été mémorisé pour "
            f"{payload.get('days', 30)} jours sur votre espace client.",
            "Si ce n'est pas vous, retirez-le et changez votre mot de passe :",
            extra.get("account_url", ""),
        ]
        return "Nouvel appareil sur votre espace client", "\n".join(lines + SIGNATURE)
    if template_code == PORTAL_LOCKED:
        lines = [
            hello,
            "",
            "Plusieurs mots de passe erronés ont été saisis pour votre espace client : l'accès est "
            f"bloqué {payload.get('minutes', 15)} minutes.",
            "Si ce n'est pas vous, réinitialisez votre mot de passe :",
            extra.get("reset_url", ""),
        ]
        return "Accès temporairement bloqué", "\n".join(lines + SIGNATURE)
    if template_code == QUOTE_SENT:
        lines = [
            f"Bonjour {name or company},",
            "",
            f"Veuillez trouver ci-joint notre devis {ref} d'un montant de {_money(payload.get('total_ttc'))} TTC.",
            f"Il est valable jusqu'au {payload.get('valid_until_label', '')}.",
            "Vous pouvez l'accepter ou le refuser en ligne depuis votre espace client.",
        ]
        return f"Devis {ref} — GTV Media Sales", "\n".join(lines + _portal(extra) + SIGNATURE)
    if template_code in (INVOICE_ISSUED, CREDIT_NOTE_ISSUED):
        if template_code == INVOICE_ISSUED:
            subject = f"Facture {ref} — GTV Media Sales"
            body = [
                f"Veuillez trouver ci-joint notre facture {ref} d'un montant de "
                f"{_money(payload.get('total_ttc'))} TTC, à régler avant le {payload.get('due_date_label', '')}."
            ]
        else:
            subject = f"Avoir {ref} — GTV Media Sales"
            body = [
                f"Veuillez trouver ci-joint l'avoir {ref} annulant la facture {payload.get('original', '')}."
            ]
        lines = [f"Bonjour {company},", "", *body]
        return subject, "\n".join(lines + _portal(extra) + SIGNATURE)
    if template_code == PAYMENT_RECEIVED:
        lines = [
            f"Bonjour {company},",
            "",
            f"Nous accusons réception de votre paiement de {_money(payload.get('amount'))} "
            f"pour la facture {payload.get('invoice_reference', '')}. Merci.",
            f"Reste à payer sur cette facture : {_money(payload.get('remaining'))}.",
            f"Votre reçu {ref} est joint à ce message.",
        ]
        return f"Reçu de paiement {ref} — GTV Media Sales", "\n".join(
            lines + _portal(extra) + SIGNATURE
        )
    if template_code == NEW_MESSAGE:
        lines = [f"Bonjour {company},", "", "Vous avez reçu un nouveau message de GTV Media Sales."]
        return "Nouveau message de GTV Media Sales", "\n".join(lines + _portal(extra) + SIGNATURE)
    if template_code == STAFF_QUOTE_DECISION:
        decision = "ACCEPTÉ" if payload.get("decision") == "ACCEPTED" else "REFUSÉ"
        lines = [
            f"Le client {company} a {decision.lower()} le devis {ref} depuis son espace client."
        ]
        if payload.get("reason"):
            lines.append(f"Motif : {payload['reason']}")
        return f"Devis {ref} {decision} par {company}", "\n".join(lines)
    if template_code == STAFF_NEW_MESSAGE:
        return f"Nouveau message de {company}", f"{company} vous a écrit depuis son espace client."
    if template_code == STAFF_CLIENT_PAYMENT:
        lines = [
            f"{company} a déclaré le paiement de la facture {ref} depuis son espace client.",
            f"Montant : {_money(payload.get('amount'))} — {payload.get('method_label', '')}, "
            f"référence {payload.get('transaction_ref', '')}.",
            "Vérifiez la réception des fonds ; à défaut, un administrateur peut annuler ce paiement.",
        ]
        return f"Paiement déclaré par {company} — facture {ref}", "\n".join(lines)
    if template_code == STAFF_CLIENT_ASSIGNED:
        lines = [
            f"{payload.get('by', 'GTV')} vous a confié le suivi du client {company}.",
            "Vous en êtes désormais le commercial responsable : ses messages vous sont adressés.",
        ]
        if extra.get("client_url"):
            lines += ["", f"Fiche client : {extra['client_url']}"]
        return f"Nouveau client dans votre portefeuille : {company}", "\n".join(lines)
    if template_code == STAFF_CLIENTS_REASSIGNED:
        count = payload.get("count", 0)
        lines = [
            f"{payload.get('by', 'GTV')} vous a transféré {count} client(s) suivi(s) jusqu'ici par "
            f"{payload.get('from', 'un collègue')}.",
            "Retrouvez-les dans Clients, filtre « Mes clients ».",
        ]
        return f"{count} client(s) ajouté(s) à votre portefeuille", "\n".join(lines)
    if template_code == STAFF_FOREIGN_PROJECT:
        lines = [
            f"{payload.get('by', 'Un collègue')} a ouvert le dossier {ref} « {payload.get('title', '')} »"
            f" pour {company}, dont vous êtes le commercial responsable."
        ]
        if extra.get("client_url"):
            lines += ["", f"Fiche client : {extra['client_url']}"]
        return f"Nouveau dossier chez votre client {company}", "\n".join(lines)
    raise ValueError(f"Modèle de notification inconnu : {template_code}")


def queue_notification(
    template_code: str,
    recipient: str,
    payload: dict[str, Any],
    channel: str = Notification.Channel.EMAIL,
) -> Notification:
    return Notification.objects.create(
        channel=channel, template_code=template_code, recipient=recipient, payload=payload
    )


def deliver_in_background(notification_id, build_extra=None) -> None:
    """Comme ``deliver``, sans faire attendre la requête HTTP : un serveur SMTP met plusieurs
    secondes à répondre. ``build_extra`` (facultatif) prépare liens et pièces jointes au moment
    de l'envoi. ``EMAIL_ASYNC=False`` (tests) rétablit un envoi immédiat."""

    def send() -> None:
        try:
            extra = build_extra() if build_extra else None
        except Exception:  # noqa: BLE001 — la ligne reste PENDING, l'action métier est déjà faite
            logger.warning(
                "Préparation de la notification %s impossible", notification_id, exc_info=True
            )
            return
        deliver(notification_id, extra)

    if not getattr(settings, "EMAIL_ASYNC", True):
        send()
        return

    def run() -> None:
        try:
            send()
        finally:
            connection.close()  # chaque fil d'exécution ouvre sa propre connexion à la base

    threading.Thread(target=run, name="gtv-email").start()


def deliver(notification_id, extra: dict[str, Any] | None = None) -> None:
    """Envoie une notification en attente. Ne lève jamais : l'erreur est consignée sur la ligne."""
    notification = Notification.objects.filter(
        pk=notification_id, status=Notification.Status.PENDING
    ).first()
    if notification is None:
        return
    try:
        extra = extra or {}
        subject, body = render(notification.template_code, notification.payload, extra)
        attachments = extra.get("attachments") or []
        if attachments:
            message = EmailMultiAlternatives(subject, body, None, [notification.recipient])
            message.attach_alternative(html_body(body), "text/html")
            for filename, content, mime in attachments:
                message.attach(filename, content, mime)
            message.send(fail_silently=False)
        else:
            send_mail(
                subject,
                body,
                None,
                [notification.recipient],
                fail_silently=False,
                html_message=html_body(body),
            )
    except Exception as exc:  # noqa: BLE001 — l'envoi ne doit jamais casser l'appelant
        logger.warning("Envoi de la notification %s impossible", notification.pk, exc_info=True)
        notification.status = Notification.Status.FAILED
        notification.error = f"{type(exc).__name__}: {exc}"[:1000]
    else:
        notification.status = Notification.Status.SENT
        notification.sent_at = timezone.now()
    notification.save(update_fields=["status", "sent_at", "error"])
