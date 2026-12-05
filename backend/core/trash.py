"""Corbeille : toute donnée supprimée y est conservée et peut être restaurée.

La donnée est retirée de sa table (aucune requête métier n'a donc à la filtrer) après avoir été
sérialisée, avec ses lignes dépendantes, dans ``TrashItem``. La restauration la réinsère à
l'identique (mêmes identifiants et dates).
"""

from django.core import serializers
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from .errors import AppError
from .models import TrashItem


def move_to_trash(objects: list, *, kind: str, label: str, user, extra: dict | None = None) -> TrashItem:
    """Archive ``objects`` (le parent en premier) puis les supprime, enfants d'abord."""
    with transaction.atomic():
        item = TrashItem.objects.create(
            kind=kind,
            label=label[:255],
            object_id=objects[0].pk,
            data=serializers.serialize("xml", objects),  # XML : dates à la microseconde
            extra=extra or {},
            deleted_by=user if getattr(user, "pk", None) else None,
        )
        for obj in reversed(objects):
            type(obj).objects.filter(pk=obj.pk).delete()
    return item


def _conflict() -> AppError:
    return AppError(
        409,
        "RESTORE_CONFLICT",
        "Restauration impossible : un élément identique existe déjà, ou une donnée liée n'existe plus.",
    )


def restore(item: TrashItem) -> None:
    """Réinsère le contenu de l'élément puis le retire de la corbeille (appeler en transaction)."""
    restored = [entry.object for entry in serializers.deserialize("xml", item.data)]
    before_save = RESTORE_HOOKS.get(item.kind)
    try:
        with transaction.atomic():
            if any(type(obj).objects.filter(pk=obj.pk).exists() for obj in restored):
                raise _conflict()
            after = before_save(item, restored) if before_save else None
            for entry in serializers.deserialize("xml", item.data):
                obj = next(o for o in restored if o.pk == entry.object.pk and type(o) is type(entry.object))
                entry.object = obj
                entry.save()
            connection.check_constraints()  # clés étrangères différées : erreur ici plutôt qu'au commit
            if after:
                after()
            item.restored_at = timezone.now()
            item.delete()
    except IntegrityError:
        raise _conflict() from None


def _restore_quote(item: TrashItem, objects: list):
    """Un devis supprimé peut avoir été « remplacé » entre-temps : numéro et version restent uniques."""
    from django.db.models import Max

    from core.references import next_reference
    from projects.models import Project
    from quotes.models import Quote, QuoteRequest

    quote = objects[0]
    if quote.reference and Quote.objects.filter(reference=quote.reference).exists():
        quote.reference = next_reference(Quote, "DEV")
    for field in ("project_id", "quote_request_id"):
        owner_id = getattr(quote, field)
        if not owner_id:
            continue
        siblings = Quote.objects.filter(**{field: owner_id})
        if siblings.filter(version=quote.version).exists():
            quote.version = siblings.aggregate(v=Max("version"))["v"] + 1
        if quote.status in (Quote.Status.DRAFT, Quote.Status.SENT) and siblings.filter(
            status__in=(Quote.Status.DRAFT, Quote.Status.SENT, Quote.Status.ACCEPTED)
        ).exists():
            quote.status = Quote.Status.REPLACED

    def after():
        _release_if_full(quote.pk)
        # La suppression avait fait reculer la demande et le projet : on les remet où ils étaient,
        # sauf s'ils ont évolué depuis.
        for model, key, pk in (
            (QuoteRequest, "request", quote.quote_request_id),
            (Project, "project", quote.project_id),
        ):
            change = item.extra.get(key)
            if change and pk:
                model.objects.filter(pk=pk, status=change["after"]).update(status=change["before"])

    return after


def _release_if_full(quote_id) -> None:
    """Les places d'un devis supprimé ont pu être prises : il revient alors en brouillon."""
    from quotes import booking
    from quotes.models import Quote

    quote = Quote.objects.filter(pk=quote_id, status=Quote.Status.SENT).first()
    if quote is None:
        return
    try:
        full = bool(booking.conflicts(quote))
    except AppError:  # période manquante sur un créneau désormais limité
        full = True
    if full:
        quote.status = Quote.Status.DRAFT
        quote.sent_at = quote.valid_until = None
        quote.save(update_fields=["status", "sent_at", "valid_until"])


def _restore_quote_line(item: TrashItem, objects: list):
    """Une ligne ne revient que sur un devis encore en brouillon, dont les totaux sont recalculés."""
    from quotes.models import Quote
    from quotes.sales import refresh_totals

    quote = Quote.objects.select_for_update().filter(pk=objects[0].quote_id).first()
    if quote is None or quote.status != Quote.Status.DRAFT:
        raise AppError(409, "RESTORE_CONFLICT",
                       "Restauration impossible : le devis de cette ligne n'existe plus ou n'est plus un brouillon.")

    def after():
        refresh_totals(quote)
        quote.save(update_fields=["total_ht", "total_tva", "total_ttc"])

    return after


RESTORE_HOOKS = {TrashItem.Kind.QUOTE: _restore_quote, TrashItem.Kind.QUOTE_LINE: _restore_quote_line}
