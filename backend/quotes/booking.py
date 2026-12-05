"""Réservation des créneaux publicitaires.

* Une capacité (passages par jour) est fixée par couple chaîne + tranche. Sans capacité, le couple
  est illimité (cas du digital).
* Rien n'est dupliqué : les places occupées se calculent à partir des lignes de devis.
  Devis envoyé et encore valable = **option** ; devis accepté = **réservation ferme**.
  Un devis brouillon, refusé, expiré, remplacé ou supprimé n'occupe donc aucune place.
* La quantité d'une ligne est répartie également sur sa période (tranche « Week-end » : samedis et
  dimanches uniquement).
"""

from collections import defaultdict
from datetime import date, timedelta

from django.db.models import Q
from django.utils import timezone

from accounts.models import Role
from core.errors import AppError
from pricing.models import RateCardLine

from .models import Quote, QuoteLine, SlotCapacity

S = Quote.Status
MAX_PERIOD_DAYS = 366
MAX_CALENDAR_DAYS = 62
MAX_CONFLICTS_SHOWN = 4
WEEKEND = RateCardLine.Daypart.WEEKEND
DAYPART_LABELS = dict(RateCardLine.Daypart.choices)


def slot_label(channel: str, daypart: str) -> str:
    return f"{channel} · {DAYPART_LABELS.get(daypart, daypart)}"


def broadcast_days(daypart: str | None, start: date, end: date) -> list[date]:
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    return [d for d in days if d.weekday() >= 5] if daypart == WEEKEND else days


def spread(daypart: str | None, quantity: int, start: date, end: date) -> dict[date, int]:
    """Passages par jour : la quantité répartie le plus également possible sur la période."""
    days = broadcast_days(daypart, start, end)
    count = len(days)
    shares = {d: (i + 1) * quantity // count - i * quantity // count for i, d in enumerate(days)}
    return {d: n for d, n in shares.items() if n}


def check_period(daypart: str | None, start: date | None, end: date | None) -> None:
    if start is None and end is None:
        return
    if start is None or end is None:
        raise AppError(400, "INVALID_PERIOD", "Indiquez la date de début et la date de fin de diffusion.")
    if end < start:
        raise AppError(400, "INVALID_PERIOD", "La date de fin de diffusion précède la date de début.")
    if (end - start).days >= MAX_PERIOD_DAYS:
        raise AppError(400, "INVALID_PERIOD", "Une période de diffusion ne peut pas dépasser un an.")
    if not broadcast_days(daypart, start, end):
        raise AppError(400, "INVALID_PERIOD", "La tranche « Week-end » exige une période contenant un samedi "
                       "ou un dimanche.")


def holding_lines(start: date, end: date):
    """Lignes qui occupent des places entre ``start`` et ``end``."""
    option = Q(quote__status=S.SENT) & (Q(quote__valid_until__isnull=True)
                                        | Q(quote__valid_until__gte=timezone.localdate()))
    return QuoteLine.objects.filter(
        option | Q(quote__status=S.ACCEPTED), start_date__lte=end, end_date__gte=start,
    )


def occupancy(slots: set[tuple[str, str]], start: date, end: date, *, exclude_quote=None) -> dict:
    """{(chaîne, tranche, jour): [passages en option, passages fermes]}."""
    used: dict = defaultdict(lambda: [0, 0])
    lines = holding_lines(start, end).filter(channel__in={c for c, _ in slots}).select_related("quote")
    if exclude_quote is not None:
        lines = lines.exclude(quote_id=exclude_quote)
    for line in lines:
        if (line.channel, line.daypart) not in slots:
            continue
        firm = line.quote.status == S.ACCEPTED
        for day, count in spread(line.daypart, line.quantity, line.start_date, line.end_date).items():
            if start <= day <= end:
                used[(line.channel, line.daypart, day)][int(firm)] += count
    return used


def _capacities_for(wanted: set) -> dict[tuple[str, str], int]:
    """Capacités des couples demandés, verrouillées pour que deux envois simultanés se suivent."""
    wanted = {(c, d) for c, d in wanted if c and d}
    if not wanted:
        return {}
    rows = SlotCapacity.objects.select_for_update().filter(channel__in={c for c, _ in wanted}).order_by("pk")
    return {(r.channel, r.daypart): r.spots_per_day for r in rows if (r.channel, r.daypart) in wanted}


def conflicts(quote: Quote) -> list[tuple[str, str, date, int, int]]:
    """Jours (à venir) où le devis dépasse les places libres : (chaîne, tranche, jour, demandé, libre).
    Lève ``PERIOD_REQUIRED`` si une ligne d'un créneau limité n'a pas de période."""
    lines = list(quote.lines.all())
    capacities = _capacities_for({(ln.channel, ln.daypart) for ln in lines})
    demand: dict = defaultdict(int)
    for line in lines:
        key = (line.channel, line.daypart)
        if key not in capacities:
            continue
        if line.start_date is None or line.end_date is None:
            raise AppError(409, "PERIOD_REQUIRED", f"Indiquez la période de diffusion de « {line.label} » "
                           f"({slot_label(*key)}), puis enregistrez le devis.")
        for day, count in spread(line.daypart, line.quantity, line.start_date, line.end_date).items():
            if day >= timezone.localdate():
                demand[(*key, day)] += count
    return _overflow(demand, capacities, exclude_quote=quote.pk)


def describe(found: list) -> str:
    parts = [f"{slot_label(channel, daypart)} le {day:%d/%m/%Y} ({wanted} demandé(s), {free} libre(s))"
             for channel, daypart, day, wanted, free in found[:MAX_CONFLICTS_SHOWN]]
    more = len(found) - len(parts)
    suffix = f" ; et {more} autre(s) jour(s)" if more > 0 else ""
    return "Créneau complet : " + " ; ".join(parts) + suffix + "."


def ensure_available(quote: Quote, *, user, reason: str = "") -> None:
    """Bloque l'envoi d'un devis qui dépasse la capacité, même si un motif est fourni."""
    found = conflicts(quote)
    if not found:
        return
    message = describe(found)
    if reason or user.role != Role.ADMIN:
        message = f"Veuillez s'il vous plaît choisir un autre créneau. {message}"
    raise AppError(409, "SLOT_FULL", message)


def check_request(selections: list[dict], start: date | None, end: date | None) -> None:
    """Demande de devis (site public et espace client) : refusée si la période choisie ne laisse pas
    assez de places. Une demande ne réserve rien : seul le devis envoyé retient les créneaux."""
    capacities = _capacities_for({(s["channel"], s["daypart"]) for s in selections})
    limited = [s for s in selections if (s["channel"], s["daypart"]) in capacities]
    if not limited:
        return
    if start is None or end is None:
        raise AppError(400, "PERIOD_REQUIRED", "Indiquez les dates de début et de fin souhaitées : les places "
                       "des créneaux choisis sont limitées.")
    today = timezone.localdate()
    if end < today:
        raise AppError(400, "INVALID_PERIOD", "La période souhaitée est déjà passée.")
    start = max(start, today)
    demand: dict = defaultdict(int)
    offers: dict = defaultdict(set)
    for item in limited:
        key = (item["channel"], item["daypart"])
        check_period(item["daypart"], start, end)
        offers[key].add(item["format_label"])
        for day, count in spread(item["daypart"], item["quantity"], start, end).items():
            demand[(*key, day)] += count
    found = _overflow(demand, capacities)
    if found:
        names = sorted({label for f in found for label in offers[f[:2]]})
        raise AppError(409, "SLOT_FULL", f"Veuillez s'il vous plaît choisir un autre créneau. {describe(found)} "
                       f"Offre(s) concernée(s) : {', '.join(names)}.")


def _overflow(demand: dict, capacities: dict, *, exclude_quote=None) -> list[tuple[str, str, date, int, int]]:
    """Jours où la demande dépasse les places libres : (chaîne, tranche, jour, demandé, libre)."""
    if not demand:
        return []
    days = [key[2] for key in demand]
    used = occupancy(set(capacities), min(days), max(days), exclude_quote=exclude_quote)
    found = []
    for key, wanted in sorted(demand.items(), key=lambda item: (item[0][2], item[0][0], item[0][1])):
        free = max(0, capacities[key[:2]] - sum(used.get(key, (0, 0))))
        if wanted > free:
            found.append((*key, wanted, free))
    return found


def limited_slots() -> list[dict]:
    """Créneaux à places limitées : les formulaires y exigent des dates."""
    return list(SlotCapacity.objects.order_by("channel", "daypart").values("channel", "daypart"))


# ── écran « Disponibilités » ─────────────────────────────────────────────────

def calendar(start: date, days: int) -> dict:
    days = max(1, min(days, MAX_CALENDAR_DAYS))
    dates = [start + timedelta(days=i) for i in range(days)]
    capacities = list(SlotCapacity.objects.order_by("channel", "daypart"))
    used = occupancy({(c.channel, c.daypart) for c in capacities}, dates[0], dates[-1])
    slots = []
    for row in capacities:
        cells = []
        for day in dates:
            optioned, booked = used.get((row.channel, row.daypart, day), (0, 0))
            cells.append({"date": day, "optioned": optioned, "booked": booked,
                          "closed": row.daypart == WEEKEND and day.weekday() < 5})
        slots.append({"channel": row.channel, "daypart": row.daypart,
                      "daypart_label": DAYPART_LABELS.get(row.daypart, row.daypart),
                      "capacity": row.spots_per_day, "cells": cells})
    return {"start": dates[0], "dates": dates, "slots": slots}


def day_detail(user, channel: str, daypart: str, day: date) -> list[dict]:
    """Devis occupant un créneau un jour donné. Un commercial ne voit pas le détail des autres."""
    from .sales import visible_quotes  # import tardif : sales utilise booking

    visible = set(visible_quotes(user).values_list("pk", flat=True))
    totals: dict = {}
    for line in holding_lines(day, day).filter(channel=channel, daypart=daypart).select_related("quote__client"):
        count = spread(line.daypart, line.quantity, line.start_date, line.end_date).get(day, 0)
        if not count:
            continue
        quote = line.quote
        mine = quote.pk in visible
        row = totals.setdefault(quote.pk, {
            "quote_id": quote.pk if mine else None,
            "reference": quote.reference if mine else None,
            "client_name": (quote.client.name if quote.client_id else None) if mine else None,
            "firm": quote.status == S.ACCEPTED,
            "spots": 0,
        })
        row["spots"] += count
    return sorted(totals.values(), key=lambda r: (not r["firm"], r["client_name"] or ""))


# ── capacités ────────────────────────────────────────────────────────────────

def list_capacities() -> list[dict]:
    """Tous les couples chaîne + tranche des grilles tarifaires, avec leur capacité (``None`` : illimité)."""
    known = {(c, d) for c, d in RateCardLine.objects.values_list("channel", "daypart").distinct()}
    current = {(r.channel, r.daypart): r.spots_per_day for r in SlotCapacity.objects.all()}
    return [{"channel": c, "daypart": d, "daypart_label": DAYPART_LABELS.get(d, d),
             "spots_per_day": current.get((c, d))}
            for c, d in sorted(known | set(current))]


def set_capacity(channel: str, daypart: str, spots: int | None) -> None:
    if spots is None:
        SlotCapacity.objects.filter(channel=channel, daypart=daypart).delete()
        return
    if (channel, daypart) not in {(r["channel"], r["daypart"]) for r in list_capacities()}:
        raise AppError(400, "UNKNOWN_SLOT", "Cette chaîne et cette tranche n'existent dans aucune grille tarifaire.")
    SlotCapacity.objects.update_or_create(channel=channel, daypart=daypart, defaults={"spots_per_day": spots})
