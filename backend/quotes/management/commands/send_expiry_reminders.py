# backend/quotes/management/commands/send_expiry_reminders.py
"""L7 — rappel d'expiration du lien de suivi, N jours avant (défaut : 3).

    python manage.py send_expiry_reminders [--days 3] [--dry-run]

À planifier une fois par jour (cron / tâche Dokploy). Chaque jeton n'est rappelé qu'UNE fois
(``reminder_sent_at``) ; les demandes closes (acceptée, refusée, expirée, clôturée) ou
supprimées sont ignorées. Le rappel n'est pas un message marketing : le consentement n'est pas
requis. Il ne contient pas le lien (seul le hachage du jeton est conservé) : il invite le
prospect à rappeler sa référence pour obtenir un nouvel accès.
"""

from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from quotes import notifications
from quotes.models import QuoteRequest, TrackingToken
from quotes.services import SUBJECT

CLOSED = (
    QuoteRequest.Status.ACCEPTE,
    QuoteRequest.Status.REFUSE,
    QuoteRequest.Status.EXPIRE,
    QuoteRequest.Status.CLOS,
)


class Command(BaseCommand):
    help = "Envoie le rappel d'expiration des liens de suivi (une seule fois par jeton)."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=settings.EXPIRY_REMINDER_DAYS)
        parser.add_argument("--dry-run", action="store_true", help="Compte sans rien envoyer.")

    def handle(self, *args, days, dry_run, **options):
        now = timezone.now()
        due = TrackingToken.objects.filter(
            subject_type=SUBJECT,
            revoked_at__isnull=True,
            reminder_sent_at__isnull=True,
            expires_at__gt=now,
            expires_at__lte=now + timedelta(days=days),
        ).values_list("pk", flat=True)

        queued, to_deliver = 0, []
        for pk in list(due):
            with transaction.atomic():
                token = (
                    TrackingToken.objects.select_for_update(skip_locked=True)
                    .filter(pk=pk, reminder_sent_at__isnull=True)
                    .first()
                )
                if token is None:  # pris par une exécution concurrente
                    continue
                request = (
                    QuoteRequest.objects.select_related("contact")
                    .filter(pk=token.subject_id, deleted_at__isnull=True)
                    .exclude(status__in=CLOSED)
                    .first()
                )
                if request is None:
                    continue
                queued += 1
                if dry_run:
                    continue
                notification = notifications.queue_notification(
                    notifications.EXPIRY_REMINDER,
                    request.contact.email,
                    {
                        "reference": request.reference,
                        "full_name": request.contact.full_name,
                        "expires_at": token.expires_at.isoformat(),
                    },
                )
                token.reminder_sent_at = now
                token.save(update_fields=["reminder_sent_at"])
                to_deliver.append(notification.pk)

        for pk in to_deliver:  # hors transaction : un SMTP lent ne bloque aucun verrou
            notifications.deliver(pk)
        verb = "à rappeler (simulation)" if dry_run else "rappel(s) mis en file"
        self.stdout.write(f"{queued} {verb}.")
