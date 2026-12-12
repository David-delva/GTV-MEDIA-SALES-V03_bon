"""Réservation des créneaux publicitaires.

* Une capacité (passages par jour) est fixée par couple chaîne + tranche. Sans capacité, le couple
  est illimité (cas du digital).
* Rien n'est dupliqué : les places occupées se calculent à partir des lignes de devis.
  Devis envoyé et encore valable = **option** ; devis accepté = **réservation ferme**.
  Un devis brouillon, refusé, expiré, remplacé ou supprimé n'occupe donc aucune place.
* La quantité d'une ligne est répartie également sur sa période (tranche « Week-end » : samedis et
  dimanches uniquement).
* **Écran publicitaire** (facultatif sur une ligne) : coupure à une heure prévue, limitée en
  secondes. Une ligne avec écran compte à la fois dans l'écran et dans la tranche.
"""

from collections import defaultdict
from datetime import date, timedelta

from django.db.models import Q
from django.utils import timezone

from core.errors import AppError
from core.models import TrashItem
from core.trash import move_to_trash
from pricing.models import RateCardLine

from .models import AdBreak, Quote, QuoteLine, SlotCapacity

S = Quote.Status
MAX_PERIOD_DAYS = 366
MAX_CALENDAR_DAYS = 62
MAX_CONFLICTS_SHOWN = 4
WEEKEND = RateCardLine.Daypart.WEEKEND
DAYPART_LABELS = dict(RateCardLine.Daypart.choices)


def slot_label(channel: str, daypart: str) -> str:
    return f"{channel} · {DAYPART_LABELS.get(daypart, daypart)}"


def broadcast_days(
    daypart: str | None, start: date, end: date, weekdays: list | None = None
) -> list[date]:
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    if daypart == WEEKEND:
        days = [d for d in days if d.weekday() >= 5]
    return [d for d in days if d.weekday() in weekdays] if weekdays else days


def spread(
    daypart: str | None, quantity: int, start: date, end: date, weekdays: list | None = None
) -> dict[date, int]:
    """Passages par jour : la quantité répartie le plus également possible sur la période."""
    days = broadcast_days(daypart, start, end, weekdays)
    if not days or quantity <= 0:
        return {}
    count = len(days)
    shares = {d: (i + 1) * quantity // count - i * quantity // count for i, d in enumerate(days)}
    return {d: n for d, n in shares.items() if n}


def line_spread(line) -> dict[date, int]:
    if line.start_date is None or line.end_date is None:
        return {}
    weekdays = line.ad_break.days if line.ad_break_id else None
    return spread(line.daypart, line.quantity, line.start_date, line.end_date, weekdays)


def check_period(
    daypart: str | None, start: date | None, end: date | None, ad_break: AdBreak | None = None
) -> None:
    if start is None and end is None:
        return
    if start is None or end is None:
        raise AppError(
            400, "INVALID_PERIOD", "Indiquez la date de début et la date de fin de diffusion."
        )
    if end < start:
        raise AppError(
            400, "INVALID_PERIOD", "La date de fin de diffusion précède la date de début."
        )
    if (end - start).days >= MAX_PERIOD_DAYS:
        raise AppError(
            400, "INVALID_PERIOD", "Une période de diffusion ne peut pas dépasser un an."
        )
    if not broadcast_days(daypart, start, end):
        raise AppError(
            400,
            "INVALID_PERIOD",
            "La tranche « Week-end » exige une période contenant un samedi ou un dimanche.",
        )
    if ad_break is not None and not broadcast_days(daypart, start, end, ad_break.days):
        raise AppError(
            400,
            "INVALID_PERIOD",
            f"L'écran « {ad_break.label} » ne passe aucun jour de cette période.",
        )


def resolve_break(break_id, channel: str | None, daypart: str | None, fmt) -> AdBreak:
    """Écran choisi pour une offre : actif, sur la même chaîne et tranche, pour un format à durée."""
    row = AdBreak.objects.filter(pk=break_id, is_active=True).first()
    if row is None or (row.channel, row.daypart) != (channel, daypart):
        raise AppError(
            400, "INVALID_AD_BREAK", "Cet écran publicitaire n'est pas proposé pour cette offre."
        )
    if fmt is None or not fmt.duration_sec:
        raise AppError(
            400, "INVALID_AD_BREAK", "Seuls les formats ayant une durée se placent dans un écran."
        )
    if fmt.duration_sec > row.duration_s:
        raise AppError(
            400,
            "INVALID_AD_BREAK",
            f"Un spot de {fmt.duration_sec} s ne tient pas dans l'écran "
            f"« {row.label} » ({row.duration_s} s).",
        )
    return row


def break_label(row: AdBreak) -> str:
    return f"{row.channel} · écran de {row.air_time:%H:%M} « {row.label} »"


def holding_lines(start: date, end: date):
    """Lignes qui occupent des places entre ``start`` et ``end``."""
    option = Q(quote__status=S.SENT) & (
        Q(quote__valid_until__isnull=True) | Q(quote__valid_until__gte=timezone.localdate())
    )
    return QuoteLine.objects.filter(
        option | Q(quote__status=S.ACCEPTED),
        start_date__lte=end,
        end_date__gte=start,
    )


def _lines_between(start: date, end: date, exclude_quote=None):
    lines = holding_lines(start, end).select_related("quote", "ad_break", "format")
    return lines if exclude_quote is None else lines.exclude(quote_id=exclude_quote)


def occupancy(slots: set[tuple[str, str]], start: date, end: date, *, exclude_quote=None) -> dict:
    """{((chaîne, tranche), jour): [passages en option, passages fermes]}."""
    used: dict = defaultdict(lambda: [0, 0])
    for line in _lines_between(start, end, exclude_quote).filter(channel__in={c for c, _ in slots}):
        if (line.channel, line.daypart) not in slots:
            continue
        firm = line.quote.status == S.ACCEPTED
        for day, count in line_spread(line).items():
            if start <= day <= end:
                used[((line.channel, line.daypart), day)][int(firm)] += count
    return used


def break_occupancy(ids: set, start: date, end: date, *, exclude_quote=None) -> dict:
    """{(écran, jour): [secondes en option, secondes fermes]}."""
    used: dict = defaultdict(lambda: [0, 0])
    for line in _lines_between(start, end, exclude_quote).filter(ad_break_id__in=ids):
        seconds = (line.format.duration_sec or 0) if line.format_id else 0
        firm = line.quote.status == S.ACCEPTED
        for day, count in line_spread(line).items():
            if start <= day <= end:
                used[(line.ad_break_id, day)][int(firm)] += count * seconds
    return used


def _capacities_for(wanted: set) -> dict[tuple[str, str], int]:
    """Capacités des couples demandés, verrouillées pour que deux envois simultanés se suivent."""
    wanted = {(c, d) for c, d in wanted if c and d}
    if not wanted:
        return {}
    rows = (
        SlotCapacity.objects.select_for_update()
        .filter(channel__in={c for c, _ in wanted})
        .order_by("pk")
    )
    return {
        (r.channel, r.daypart): r.spots_per_day for r in rows if (r.channel, r.daypart) in wanted
    }


def _breaks_for(ids: set) -> dict:
    if not ids:
        return {}
    return {r.pk: r for r in AdBreak.objects.select_for_update().filter(pk__in=ids).order_by("pk")}


def _overflow(demand: dict, capacity: dict, used: dict, label, unit: str) -> list[dict]:
    """Jours où la demande ``{(clé, jour): quantité}`` dépasse ce qui reste libre."""
    found = []
    for (key, day), wanted in demand.items():
        free = max(0, capacity[key] - sum(used.get((key, day), (0, 0))))
        if wanted > free:
            found.append(
                {
                    "key": key,
                    "label": label(key),
                    "day": day,
                    "wanted": wanted,
                    "free": free,
                    "unit": unit,
                }
            )
    return found


def _all_overflows(
    slot_demand: dict, capacities: dict, break_demand: dict, breaks: dict, exclude_quote=None
) -> list:
    found = []
    if slot_demand:
        days = [day for _, day in slot_demand]
        used = occupancy(set(capacities), min(days), max(days), exclude_quote=exclude_quote)
        found += _overflow(slot_demand, capacities, used, lambda k: slot_label(*k), "passage(s)")
    if break_demand:
        days = [day for _, day in break_demand]
        used = break_occupancy(set(breaks), min(days), max(days), exclude_quote=exclude_quote)
        found += _overflow(
            break_demand,
            {pk: r.duration_s for pk, r in breaks.items()},
            used,
            lambda k: break_label(breaks[k]),
            "seconde(s)",
        )
    return sorted(found, key=lambda f: (f["day"], f["label"]))


def conflicts(quote: Quote) -> list[dict]:
    """Jours (à venir) où le devis dépasse les places libres, dans une tranche ou un écran.
    Lève ``PERIOD_REQUIRED`` si une ligne limitée n'a pas de période."""
    lines = list(quote.lines.select_related("ad_break", "format"))
    capacities = _capacities_for({(ln.channel, ln.daypart) for ln in lines})
    breaks = _breaks_for({ln.ad_break_id for ln in lines if ln.ad_break_id})
    slot_demand: dict = defaultdict(int)
    break_demand: dict = defaultdict(int)
    for line in lines:
        key = (line.channel, line.daypart)
        if key not in capacities and not line.ad_break_id:
            continue
        if line.start_date is None or line.end_date is None:
            where = break_label(line.ad_break) if line.ad_break_id else slot_label(*key)
            raise AppError(
                409,
                "PERIOD_REQUIRED",
                f"Indiquez la période de diffusion de « {line.label} » "
                f"({where}), puis enregistrez le devis.",
            )
        for day, count in line_spread(line).items():
            if day < timezone.localdate():
                continue
            if key in capacities:
                slot_demand[(key, day)] += count
            if line.ad_break_id:
                break_demand[(line.ad_break_id, day)] += count * (line.format.duration_sec or 0)
    return _all_overflows(slot_demand, capacities, break_demand, breaks, exclude_quote=quote.pk)


def describe(found: list) -> str:
    parts = [
        f"{f['label']} le {f['day']:%d/%m/%Y} ({f['wanted']} {f['unit']} demandé(es), {f['free']} libre(s))"
        for f in found[:MAX_CONFLICTS_SHOWN]
    ]
    more = len(found) - len(parts)
    suffix = f" ; et {more} autre(s) cas" if more > 0 else ""
    return "Créneau complet : " + " ; ".join(parts) + suffix + "."


def ensure_available(quote: Quote) -> None:
    """Bloque l'envoi ou la programmation d'un devis qui dépasse la capacité disponible."""
    found = conflicts(quote)
    if not found:
        return
    raise AppError(
        409, "SLOT_FULL", f"Veuillez s'il vous plaît choisir un autre créneau. {describe(found)}"
    )


def ensure_scheduled_if_limited(quote: Quote) -> None:
    """Refuse de facturer une commande dont une ligne limitée (capacité ou écran) n'est pas programmée."""
    lines = list(quote.lines.select_related("ad_break"))
    capacities = _capacities_for({(ln.channel, ln.daypart) for ln in lines})
    for line in lines:
        key = (line.channel, line.daypart)
        if (key in capacities or line.ad_break_id) and (
            line.start_date is None or line.end_date is None
        ):
            where = break_label(line.ad_break) if line.ad_break_id else slot_label(*key)
            raise AppError(
                409,
                "PERIOD_REQUIRED",
                f"Programmez la diffusion de « {line.label} » ({where}) avant de facturer cette commande.",
            )


def validate_break_update(row: AdBreak, *, new_duration_s: int, new_days: list[int]) -> None:
    """Empêche de réduire la durée ou les jours d'un écran si cela invalide ou sature des
    devis actifs (brouillon, envoyé non expiré ou accepté)."""
    today = timezone.localdate()
    active_q = (
        Q(quote__status=S.DRAFT)
        | Q(quote__status=S.ACCEPTED)
        | (
            Q(quote__status=S.SENT)
            & (Q(quote__valid_until__isnull=True) | Q(quote__valid_until__gte=today))
        )
    )
    active_lines = list(row.lines.filter(active_q).select_related("quote", "format"))
    if not active_lines:
        return
    for line in active_lines:
        dur = (line.format.duration_sec or 0) if line.format_id else 0
        if dur > new_duration_s:
            raise AppError(
                409,
                "AD_BREAK_IN_USE",
                f"Impossible de réduire la durée à {new_duration_s} s : le devis {line.quote.reference} "
                f"contient un spot de {dur} s.",
            )
        if (
            line.start_date
            and line.end_date
            and not broadcast_days(line.daypart, line.start_date, line.end_date, new_days)
        ):
            raise AppError(
                409,
                "AD_BREAK_IN_USE",
                f"Impossible de modifier les jours : le devis {line.quote.reference} n'aurait plus aucun "
                "jour de diffusion sur cet écran.",
            )
    holding = [
        ln
        for ln in active_lines
        if ln.quote.status != S.DRAFT and ln.start_date is not None and ln.end_date is not None
    ]
    demand: dict[date, int] = defaultdict(int)
    for line in holding:
        dur = (line.format.duration_sec or 0) if line.format_id else 0
        for day, count in spread(
            line.daypart, line.quantity, line.start_date, line.end_date, new_days
        ).items():
            if day >= today:
                demand[day] += count * dur
    for day, wanted in sorted(demand.items()):
        if wanted > new_duration_s:
            raise AppError(
                409,
                "AD_BREAK_IN_USE",
                f"Impossible d'appliquer cette modification : le {day:%d/%m/%Y}, l'écran aurait "
                f"{wanted} s réservées pour {new_duration_s} s disponibles.",
            )


def check_request(
    selections: list[dict], start: date | None, end: date | None
) -> dict[int, AdBreak]:
    """Demande de devis (site public et espace client) : refusée si la période choisie ne laisse pas
    assez de places. Une demande ne réserve rien : seul le devis envoyé retient les créneaux.
    Retourne les écrans choisis, par position de la sélection."""
    chosen = {
        index: resolve_break(s["ad_break_id"], s["channel"], s["daypart"], s["format"])
        for index, s in enumerate(selections)
        if s.get("ad_break_id")
    }
    capacities = _capacities_for({(s["channel"], s["daypart"]) for s in selections})
    limited = [
        (i, s)
        for i, s in enumerate(selections)
        if (s["channel"], s["daypart"]) in capacities or i in chosen
    ]
    if not limited:
        return chosen
    if start is None or end is None:
        raise AppError(
            400,
            "PERIOD_REQUIRED",
            "Indiquez les dates de début et de fin souhaitées : les places "
            "des créneaux choisis sont limitées.",
        )
    today = timezone.localdate()
    if end < today:
        raise AppError(400, "INVALID_PERIOD", "La période souhaitée est déjà passée.")
    start = max(start, today)
    breaks = _breaks_for({r.pk for r in chosen.values()})
    slot_demand: dict = defaultdict(int)
    break_demand: dict = defaultdict(int)
    offers: dict = defaultdict(set)
    for index, item in limited:
        key = (item["channel"], item["daypart"])
        row = chosen.get(index)
        check_period(item["daypart"], start, end, row)
        label = item["format_label"]
        offers[key].add(label)
        if row:
            offers[row.pk].add(label)
        shares = spread(item["daypart"], item["quantity"], start, end, row.days if row else None)
        for day, count in shares.items():
            if key in capacities:
                slot_demand[(key, day)] += count
            if row:
                break_demand[(row.pk, day)] += count * item["format"].duration_sec
    found = _all_overflows(slot_demand, capacities, break_demand, breaks)
    if found:
        names = sorted({label for f in found for label in offers[f["key"]]})
        raise AppError(
            409,
            "SLOT_FULL",
            f"Veuillez s'il vous plaît choisir un autre créneau. {describe(found)} "
            f"Offre(s) concernée(s) : {', '.join(names)}.",
        )
    return chosen


def delete_break(row: AdBreak, *, user) -> None:
    """Un écran déjà utilisé sur un devis se désactive ; sinon il part à la corbeille."""
    if row.lines.exists():
        raise AppError(
            409,
            "AD_BREAK_USED",
            "Cet écran figure sur des devis : désactivez-le plutôt que de le supprimer.",
        )
    move_to_trash([row], kind=TrashItem.Kind.AD_BREAK, label=break_label(row), user=user)


def limited_slots() -> list[dict]:
    """Créneaux à places limitées : les formulaires y exigent des dates."""
    return list(SlotCapacity.objects.order_by("channel", "daypart").values("channel", "daypart"))


# ── écran « Disponibilités » ─────────────────────────────────────────────────


def _cells(dates: list, used: dict, key, closed) -> list[dict]:
    cells = []
    for day in dates:
        optioned, booked = used.get((key, day), (0, 0))
        cells.append({"date": day, "optioned": optioned, "booked": booked, "closed": closed(day)})
    return cells


def calendar(start: date, days: int) -> dict:
    days = max(1, min(days, MAX_CALENDAR_DAYS))
    dates = [start + timedelta(days=i) for i in range(days)]
    capacities = {(c.channel, c.daypart): c.spots_per_day for c in SlotCapacity.objects.all()}
    breaks = list(AdBreak.objects.filter(is_active=True).order_by("channel", "air_time", "label"))
    # Tranches vendues sur la période, même sans capacité : les ventes restent visibles en planification.
    sold = set(
        holding_lines(dates[0], dates[-1])
        .filter(channel__isnull=False, daypart__isnull=False)
        .exclude(channel="")
        .exclude(daypart="")
        .values_list("channel", "daypart")
        .distinct()
    )
    keys = sorted(set(capacities) | {(b.channel, b.daypart) for b in breaks} | sold)
    used = occupancy(set(keys), dates[0], dates[-1])
    used_s = break_occupancy({b.pk for b in breaks}, dates[0], dates[-1])
    slots = []
    for key in keys:
        channel, daypart = key
        slots.append(
            {
                "channel": channel,
                "daypart": daypart,
                "daypart_label": DAYPART_LABELS.get(daypart, daypart),
                "capacity": capacities.get(key),  # None : tranche sans limite de passages
                "cells": _cells(dates, used, key, lambda d, p=daypart: not broadcast_days(p, d, d)),
                "breaks": [
                    {
                        "id": b.pk,
                        "label": b.label,
                        "air_time": f"{b.air_time:%H:%M}",
                        "duration_s": b.duration_s,
                        "cells": _cells(
                            dates,
                            used_s,
                            b.pk,
                            lambda d, b=b: not broadcast_days(b.daypart, d, d, b.days),
                        ),
                    }
                    for b in breaks
                    if (b.channel, b.daypart) == key
                ],
            }
        )
    return {"start": dates[0], "dates": dates, "slots": slots}


def day_detail(user, channel: str, daypart: str, day: date, ad_break=None) -> list[dict]:
    """Devis occupant un créneau (ou un écran) un jour donné. Un commercial ne voit pas le détail
    des dossiers des autres."""
    from .sales import visible_quotes  # import tardif : sales utilise booking

    visible = set(visible_quotes(user).values_list("pk", flat=True))
    totals: dict = {}
    lines = (
        _lines_between(day, day)
        .filter(channel=channel, daypart=daypart)
        .select_related("quote__client")
    )
    if ad_break:
        lines = lines.filter(ad_break_id=ad_break)
    for line in lines:
        count = line_spread(line).get(day, 0)
        if not count:
            continue
        quote = line.quote
        mine = quote.pk in visible
        row = totals.setdefault(
            quote.pk,
            {
                "quote_id": quote.pk if mine else None,
                "reference": quote.reference if mine else None,
                "client_name": (quote.client.name if quote.client_id else None) if mine else None,
                "firm": quote.status == S.ACCEPTED,
                "spots": 0,
            },
        )
        row["spots"] += count
    return sorted(totals.values(), key=lambda r: (not r["firm"], r["client_name"] or ""))


def break_options(
    channel: str,
    daypart: str,
    fmt,
    quantity: int,
    start: date | None,
    end: date | None,
    *,
    exclude_quote=None,
) -> list[dict]:
    """Écrans proposables pour une offre. ``fits`` : la quantité tient sur la période (``None`` tant
    que la période n'est pas choisie)."""
    if fmt is None or not fmt.duration_sec:
        return []
    rows = [
        r
        for r in AdBreak.objects.filter(is_active=True, channel=channel, daypart=daypart).order_by(
            "air_time", "label"
        )
        if r.duration_s >= fmt.duration_sec
    ]
    dated = bool(start and end and 0 <= (end - start).days < MAX_PERIOD_DAYS)
    if dated:
        start = max(start, timezone.localdate())
        dated = start <= end
    used = (
        break_occupancy({r.pk for r in rows}, start, end, exclude_quote=exclude_quote)
        if dated
        else {}
    )
    options = []
    for row in rows:
        fits = None
        if dated:
            shares = spread(daypart, quantity, start, end, row.days)
            fits = bool(shares) and all(
                count * fmt.duration_sec <= row.duration_s - sum(used.get((row.pk, day), (0, 0)))
                for day, count in shares.items()
            )
        options.append(
            {
                "id": row.pk,
                "label": row.label,
                "air_time": f"{row.air_time:%H:%M}",
                "days": row.days,
                "fits": fits,
            }
        )
    return options


# ── conducteur de diffusion ──────────────────────────────────────────────────


def day_rundown(user, day: date, *, include_options: bool = False) -> dict:
    """Ce qui doit passer un jour donné, chaîne par chaîne : les écrans à leur heure, puis les
    spots sans horaire précis (à placer par la régie). Un commercial ne voit pas le nom des clients
    des autres."""
    from .sales import visible_quotes  # import tardif : sales utilise booking

    visible = set(visible_quotes(user).values_list("pk", flat=True))
    lines = _lines_between(day, day).filter(channel__isnull=False).exclude(channel="")
    if not include_options:
        lines = lines.filter(quote__status=S.ACCEPTED)
    in_breaks: dict = defaultdict(list)
    loose: dict = defaultdict(list)
    for line in lines.select_related(
        "quote__client", "quote__project", "quote__quote_request", "format"
    ).order_by("quote__reference", "sort_order"):
        count = line_spread(line).get(day, 0)
        if not count:
            continue
        quote = line.quote
        mine = quote.pk in visible
        spot = {
            "quote_id": quote.pk if mine else None,
            "reference": quote.reference if mine else None,
            "client_name": (quote.client.name if quote.client_id else None) if mine else None,
            "format_label": line.label,
            # de quoi parle la diffusion : l'objet du devis (titre du projet) et l'objectif du client
            "subject": quote.title if mine else None,
            "objective": (quote.quote_request.objective if quote.quote_request_id else None)
            if mine
            else None,
            "start_date": line.start_date,
            "end_date": line.end_date,
            "duration_s": line.format.duration_sec if line.format_id else None,
            "spots": count,
            "firm": quote.status == S.ACCEPTED,
        }
        if line.ad_break_id:
            in_breaks[line.ad_break_id].append(spot)
        else:
            loose[(line.channel, line.daypart)].append(spot)

    breaks = [
        b
        for b in AdBreak.objects.order_by("air_time", "label")
        if b.pk in in_breaks or (b.is_active and broadcast_days(b.daypart, day, day, b.days))
    ]
    channels = []
    for channel in sorted({b.channel for b in breaks} | {c for c, _ in loose}):
        channels.append(
            {
                "channel": channel,
                "breaks": [
                    {
                        "id": b.pk,
                        "air_time": f"{b.air_time:%H:%M}",
                        "label": b.label,
                        "duration_s": b.duration_s,
                        "used_s": sum(
                            x["spots"] * (x["duration_s"] or 0) for x in in_breaks.get(b.pk, [])
                        ),
                        "spots": in_breaks.get(b.pk, []),
                    }
                    for b in breaks
                    if b.channel == channel
                ],
                "unslotted": [
                    {
                        "daypart": daypart,
                        "daypart_label": DAYPART_LABELS.get(daypart, daypart or "Sans tranche"),
                        "spots": spots,
                    }
                    for (c, daypart), spots in sorted(
                        loose.items(), key=lambda kv: (kv[0][0], str(kv[0][1]))
                    )
                    if c == channel
                ],
            }
        )

    # commandes sans dates : elles n'apparaissent dans aucun jour tant qu'elles ne sont pas programmées
    undated = (
        QuoteLine.objects.filter(
            quote__status=S.ACCEPTED,
            quote_id__in=visible,
            start_date__isnull=True,
            channel__isnull=False,
        )
        .exclude(channel="")
        .select_related("quote__client")
        .order_by("quote__reference")
    )
    unscheduled = {
        ln.quote_id: {
            "quote_id": ln.quote_id,
            "reference": ln.quote.reference,
            "client_name": ln.quote.client.name if ln.quote.client_id else None,
        }
        for ln in undated
    }
    return {"date": day, "channels": channels, "unscheduled": list(unscheduled.values())}


# ── capacités ────────────────────────────────────────────────────────────────


def list_capacities() -> list[dict]:
    """Tous les couples chaîne + tranche des grilles tarifaires, avec leur capacité (``None`` : illimité)."""
    known = {(c, d) for c, d in RateCardLine.objects.values_list("channel", "daypart").distinct()}
    current = {(r.channel, r.daypart): r.spots_per_day for r in SlotCapacity.objects.all()}
    return [
        {
            "channel": c,
            "daypart": d,
            "daypart_label": DAYPART_LABELS.get(d, d),
            "spots_per_day": current.get((c, d)),
        }
        for c, d in sorted(known | set(current))
    ]


def set_capacity(channel: str, daypart: str, spots: int | None) -> None:
    if spots is None:
        SlotCapacity.objects.filter(channel=channel, daypart=daypart).delete()
        return
    if (channel, daypart) not in {(r["channel"], r["daypart"]) for r in list_capacities()}:
        raise AppError(
            400,
            "UNKNOWN_SLOT",
            "Cette chaîne et cette tranche n'existent dans aucune grille tarifaire.",
        )
    SlotCapacity.objects.update_or_create(
        channel=channel, daypart=daypart, defaults={"spots_per_day": spots}
    )
