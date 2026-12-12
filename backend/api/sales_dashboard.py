"""``GET /api/dashboard`` (R7) — tableau de bord commercial.

Périmètre : un COMMERCIAL ne voit que ses ventes (projets dont il est responsable) ; ADMIN et
DG voient tout et peuvent filtrer par commercial (``?ownerId=``).

Paramètre ``period`` : ``30d`` | ``90d`` | ``12m`` (défaut) | ``ytd`` — s'applique aux indicateurs,
aux répartitions et aux classements. La courbe d'évolution couvre toujours les 12 derniers mois.

Montants en TTC sauf mention. « Facturé net » = factures − avoirs de la période.
"""

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Avg, Count, Q, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone

from accounts.models import Role, User
from billing.models import Invoice, Payment
from billing.serializers import overdue_days
from core.models import AuditLog
from projects.models import Project, ProjectFollowUp
from quotes.models import Quote, QuoteLine, QuoteRequest
from quotes.sales import expire_overdue_quotes, official_quotes, owned_by

PERIODS = {"30d": 30, "90d": 90, "12m": 365}
SALES_ACTIONS = (
    "PROJECT_CREATED",
    "PROJECT_SUBMITTED",
    "QUOTE_CREATED",
    "QUOTE_SENT",
    "QUOTE_ACCEPTED",
    "QUOTE_REFUSED",
    "QUOTE_DELETED",
    "INVOICE_ISSUED",
    "INVOICE_SENT",
    "CREDIT_NOTE_ISSUED",
    "PAYMENT_RECORDED",
    "PAYMENT_DECLARED_BY_CLIENT",
    "PAYMENT_CONFIRMED",
    "PAYMENT_CANCELLED",
    "VISITOR_REQUEST_CONVERTED",
    "PORTAL_MESSAGE_SENT",
)
ACTION_LABELS = {
    "PROJECT_CREATED": "Projet créé",
    "PROJECT_SUBMITTED": "Projet soumis",
    "QUOTE_CREATED": "Devis généré",
    "QUOTE_SENT": "Devis envoyé",
    "QUOTE_ACCEPTED": "Devis accepté",
    "QUOTE_REFUSED": "Devis refusé",
    "QUOTE_DELETED": "Devis supprimé",
    "INVOICE_ISSUED": "Facture émise",
    "INVOICE_SENT": "Facture envoyée",
    "CREDIT_NOTE_ISSUED": "Avoir émis",
    "PAYMENT_RECORDED": "Paiement encaissé",
    "PAYMENT_DECLARED_BY_CLIENT": "Paiement déclaré par le client",
    "PAYMENT_CONFIRMED": "Paiement validé",
    "PAYMENT_CANCELLED": "Paiement annulé",
    "VISITOR_REQUEST_CONVERTED": "Demande transformée en devis",
    "PORTAL_MESSAGE_SENT": "Message d'un client",
}
DAYPART_LABELS = {"PRIME": "Prime time", "DAY": "Journée", "NUIT": "Nuit", "WEEKEND": "Week-end"}
ZERO = Decimal(0)


def period_bounds(period: str, today: date) -> tuple[date, date, date]:
    """``(début, fin, début de la période précédente)`` — bornes incluses."""
    if period == "ytd":
        start = date(today.year, 1, 1)
        length = (today - start).days + 1
    else:
        length = PERIODS.get(period, 365)
        start = today - timedelta(days=length - 1)
    return start, today, start - timedelta(days=length)


def _sum(qs, field: str) -> Decimal:
    return qs.aggregate(s=Sum(field))["s"] or ZERO


def _delta(current: Decimal, previous: Decimal) -> float | None:
    if not previous:
        return None
    return float(round((current - previous) / abs(previous) * 100, 1))


def _months(today: date, count: int = 12) -> list[date]:
    first = date(today.year, today.month, 1)
    months = []
    for _ in range(count):
        months.append(first)
        first = (first - timedelta(days=1)).replace(day=1)
    return list(reversed(months))


GROUPS = {"day": 30, "week": 12, "month": 12, "year": 5}


def _bucket_starts(today: date, group: str) -> list[date]:
    """Débuts des tranches (la plus ancienne d'abord) : 30 jours, 12 semaines, 12 mois ou 5 ans."""
    count = GROUPS[group]
    if group == "day":
        return [today - timedelta(days=count - 1 - i) for i in range(count)]
    if group == "week":
        monday = today - timedelta(days=today.weekday())
        return [monday - timedelta(weeks=count - 1 - i) for i in range(count)]
    if group == "month":
        return _months(today, count)
    return [date(today.year - count + 1 + i, 1, 1) for i in range(count)]


def _bucket_of(day: date, group: str) -> date:
    if group == "day":
        return day
    if group == "week":
        return day - timedelta(days=day.weekday())
    if group == "month":
        return day.replace(day=1)
    return date(day.year, 1, 1)


def sales_series(invoices, payments, quotes, today: date, group: str) -> dict:
    """Ventes classées par jour, semaine, mois ou année : facturé net, encaissé, devis gagnés."""
    group = group if group in GROUPS else "month"
    starts = _bucket_starts(today, group)
    first = starts[0]
    points = {
        s: {"start": s, "invoiced": ZERO, "collected": ZERO, "won": ZERO, "won_count": 0}
        for s in starts
    }
    for day, amount in invoices.filter(issue_date__gte=first).values_list(
        "issue_date", "total_ttc"
    ):
        points[_bucket_of(day, group)]["invoiced"] += amount
    for day, amount in payments.filter(paid_on__gte=first).values_list("paid_on", "amount"):
        points[_bucket_of(day, group)]["collected"] += amount
    won = quotes.filter(status=Quote.Status.ACCEPTED, client_decision_at__date__gte=first)
    for moment, amount in won.values_list("client_decision_at", "total_ttc"):
        point = points[_bucket_of(timezone.localtime(moment).date(), group)]
        point["won"] += amount
        point["won_count"] += 1
    return {"group": group, "points": list(points.values())}


def pipeline_funnel(invoices, quotes, scoped_owner, start: date, end: date) -> list[dict]:
    """Tunnel de vente de la période : demandes → devis → acceptés → facturés → payés."""
    requests = QuoteRequest.objects.filter(
        deleted_at__isnull=True, submitted_at__date__gte=start, submitted_at__date__lte=end
    )
    if scoped_owner:
        requests = requests.filter(project__owner_id=scoped_owner)
    created = quotes.filter(created_at__date__gte=start, created_at__date__lte=end)
    accepted = quotes.filter(
        status=Quote.Status.ACCEPTED,
        client_decision_at__date__gte=start,
        client_decision_at__date__lte=end,
    )
    issued = invoices.filter(
        kind=Invoice.Kind.INVOICE, issue_date__gte=start, issue_date__lte=end
    ).exclude(status=Invoice.Status.CANCELLED)
    paid = issued.filter(status=Invoice.Status.PAID)
    return [
        {"key": "requests", "label": "Demandes reçues", "count": requests.count(), "amount": ZERO},
        {
            "key": "quotes",
            "label": "Devis créés",
            "count": created.count(),
            "amount": _sum(created, "total_ttc"),
        },
        {
            "key": "accepted",
            "label": "Devis acceptés",
            "count": accepted.count(),
            "amount": _sum(accepted, "total_ttc"),
        },
        {
            "key": "invoiced",
            "label": "Commandes facturées",
            "count": issued.count(),
            "amount": _sum(issued, "total_ttc"),
        },
        {
            "key": "paid",
            "label": "Factures payées",
            "count": paid.count(),
            "amount": _sum(paid, "total_ttc"),
        },
    ]


def build_dashboard(user, *, period: str = "12m", owner_id=None, group: str = "month") -> dict:
    expire_overdue_quotes()
    today = timezone.localdate()
    start, end, prev_start = period_bounds(period, today)

    projects = Project.objects.all()
    quotes = official_quotes()
    invoices = Invoice.objects.all()
    payments = Payment.objects.filter(status=Payment.Status.CONFIRMED, cancelled_at__isnull=True)
    follow_ups = ProjectFollowUp.objects.filter(completed_at__isnull=True)
    scoped_owner = user.id if user.role == Role.COMMERCIAL else owner_id
    if scoped_owner:
        projects = projects.filter(owner_id=scoped_owner)
        quotes = quotes.filter(owned_by(scoped_owner))
        invoices = invoices.filter(owned_by(scoped_owner, "quote__"))
        payments = payments.filter(owned_by(scoped_owner, "invoice__quote__"))
        follow_ups = follow_ups.filter(project__owner_id=scoped_owner)

    in_period = Q(issue_date__gte=start, issue_date__lte=end)
    in_prev = Q(issue_date__gte=prev_start, issue_date__lt=start)
    invoiced = _sum(invoices.filter(in_period), "total_ttc")
    invoiced_ht = _sum(invoices.filter(in_period), "total_ht")
    invoiced_prev = _sum(invoices.filter(in_prev), "total_ttc")
    collected = _sum(payments.filter(paid_on__gte=start, paid_on__lte=end), "amount")
    collected_prev = _sum(payments.filter(paid_on__gte=prev_start, paid_on__lt=start), "amount")

    open_invoices = list(
        invoices.filter(
            kind=Invoice.Kind.INVOICE,
            status__in=(Invoice.Status.ISSUED, Invoice.Status.PARTIALLY_PAID),
        )
        .select_related("client")
        .prefetch_related("credit_notes")
    )
    outstanding = sum((i.balance_due for i in open_invoices), ZERO)
    overdue = [i for i in open_invoices if overdue_days(i, today) > 0]

    sent_in_period = quotes.filter(sent_at__date__gte=start, sent_at__date__lte=end)
    decided = quotes.filter(client_decision_at__date__gte=start, client_decision_at__date__lte=end)
    accepted = decided.filter(status=Quote.Status.ACCEPTED)
    refused_count = decided.filter(status=Quote.Status.REFUSED).count()
    expired_count = quotes.filter(
        status=Quote.Status.EXPIRED, valid_until__gte=start, valid_until__lte=end
    ).count()
    accepted_count = accepted.count()
    closed_total = accepted_count + refused_count + expired_count
    pending = quotes.filter(status=Quote.Status.SENT)

    # délai moyen d'encaissement : émission -> dernier paiement, factures soldées de la période
    paid_invoices = invoices.filter(
        kind=Invoice.Kind.INVOICE, status=Invoice.Status.PAID, issue_date__gte=start
    )
    delays = []
    for inv in paid_invoices.prefetch_related("payments")[:500]:
        dates = [
            p.paid_on
            for p in inv.payments.all()
            if p.status == Payment.Status.CONFIRMED and p.cancelled_at is None
        ]
        if dates:
            delays.append((max(dates) - inv.issue_date).days)

    kpis = {
        "invoiced": invoiced,
        "invoiced_ht": invoiced_ht,
        "invoiced_delta_pct": _delta(invoiced, invoiced_prev),
        "collected": collected,
        "collected_delta_pct": _delta(collected, collected_prev),
        "outstanding": outstanding,
        "overdue_amount": sum((i.balance_due for i in overdue), ZERO),
        "overdue_count": len(overdue),
        "quotes_sent": sent_in_period.count(),
        "quotes_accepted": accepted_count,
        "conversion_rate": round(accepted_count / closed_total * 100, 1) if closed_total else None,
        "average_deal": (accepted.aggregate(a=Avg("total_ttc"))["a"] or ZERO).quantize(
            Decimal("1")
        ),
        "pipeline_value": _sum(pending, "total_ttc"),
        "pipeline_count": pending.count(),
        "open_projects": projects.exclude(
            status__in=(Project.Status.CLOSED_WON, Project.Status.CLOSED_LOST)
        ).count(),
        "visitor_requests_pending": QuoteRequest.objects.filter(
            deleted_at__isnull=True,
            project__isnull=True,
            status__in=(QuoteRequest.Status.SOUMISE, QuoteRequest.Status.ACCUSE_RECU),
        ).count(),
        "avg_collection_days": round(sum(delays) / len(delays)) if delays else None,
        "collection_rate": round(float(collected / invoiced * 100), 1) if invoiced > 0 else None,
    }

    # évolution sur 12 mois
    months = _months(today)
    first_month = months[0]
    inv_by_month = dict(
        invoices.filter(issue_date__gte=first_month)
        .annotate(m=TruncMonth("issue_date"))
        .values("m")
        .annotate(s=Sum("total_ttc"))
        .values_list("m", "s")
    )
    pay_by_month = dict(
        payments.filter(paid_on__gte=first_month)
        .annotate(m=TruncMonth("paid_on"))
        .values("m")
        .annotate(s=Sum("amount"))
        .values_list("m", "s")
    )
    won_by_month = dict(
        quotes.filter(status=Quote.Status.ACCEPTED, client_decision_at__date__gte=first_month)
        .annotate(m=TruncMonth("client_decision_at", tzinfo=timezone.get_current_timezone()))
        .values("m")
        .annotate(s=Sum("total_ttc"))
        .values_list("m", "s")
    )
    won_by_month = {(k.date() if hasattr(k, "date") else k): v for k, v in won_by_month.items()}
    monthly = [
        {
            "month": m.isoformat()[:7],
            "invoiced": inv_by_month.get(m, ZERO),
            "collected": pay_by_month.get(m, ZERO),
            "won": won_by_month.get(m, ZERO),
        }
        for m in months
    ]

    # répartitions
    funnel_counts = dict(projects.values_list("status").annotate(n=Count("pk")).order_by())
    funnel = [
        {"status": s, "label": label, "count": funnel_counts.get(s, 0)}
        for s, label in Project.Status.choices
    ]
    quote_counts = dict(
        quotes.filter(created_at__date__gte=start)
        .values_list("status")
        .annotate(n=Count("pk"))
        .order_by()
    )
    quotes_by_status = [
        {"status": s, "label": label, "count": quote_counts.get(s, 0)}
        for s, label in Quote.Status.choices
        if s != Quote.Status.REPLACED
    ]

    top_clients = [
        {"client_id": r["client_id"], "name": r["client__name"], "amount": r["s"], "count": r["n"]}
        for r in invoices.filter(in_period)
        .values("client_id", "client__name")
        .annotate(
            s=Sum("total_ttc"),
            n=Count(
                "id", filter=Q(kind=Invoice.Kind.INVOICE) & ~Q(status=Invoice.Status.CANCELLED)
            ),
        )
        .filter(s__gt=0)
        .order_by("-s")[:7]
    ]

    won_lines = QuoteLine.objects.filter(quote__in=accepted)
    by_format = [
        {"label": r["label"], "amount": r["s"], "spots": r["q"]}
        for r in won_lines.values("label")
        .annotate(s=Sum("total_ht"), q=Sum("quantity"))
        .order_by("-s")[:8]
    ]
    by_channel = [
        {"label": r["channel"] or "—", "amount": r["s"]}
        for r in won_lines.values("channel").annotate(s=Sum("total_ht")).order_by("-s")
    ]
    by_daypart = [
        {"label": DAYPART_LABELS.get(r["daypart"], r["daypart"] or "—"), "amount": r["s"]}
        for r in won_lines.values("daypart").annotate(s=Sum("total_ht")).order_by("-s")
    ]

    method_labels = dict(Payment.Method.choices)
    payment_methods = [
        {
            "method": r["method"],
            "label": method_labels.get(r["method"], r["method"]),
            "amount": r["s"],
            "count": r["n"],
        }
        for r in payments.filter(paid_on__gte=start, paid_on__lte=end)
        .values("method")
        .annotate(s=Sum("amount"), n=Count("id"))
        .order_by("-s")
    ]

    buckets = [
        ("not_due", "Non échues"),
        ("d30", "1–30 j"),
        ("d60", "31–60 j"),
        ("d90", "61–90 j"),
        ("d90p", "+90 j"),
    ]
    aging_amounts = defaultdict(lambda: ZERO)
    for inv in open_invoices:
        days = overdue_days(inv, today)
        key = (
            "not_due"
            if days == 0
            else "d30"
            if days <= 30
            else "d60"
            if days <= 60
            else "d90"
            if days <= 90
            else "d90p"
        )
        aging_amounts[key] += inv.balance_due
    aging = [{"bucket": k, "label": label, "amount": aging_amounts[k]} for k, label in buckets]

    by_commercial = []
    if user.role != Role.COMMERCIAL:
        sellers = (
            User.objects.filter(
                Q(owned_projects__isnull=False)
                | Q(created_quotes__isnull=False, created_quotes__project__isnull=True)
            )
            .distinct()
            .order_by("name")
        )
        for seller in sellers:
            q_seller = official_quotes().filter(owned_by(seller.id))
            dec = q_seller.filter(
                client_decision_at__date__gte=start, client_decision_at__date__lte=end
            )
            won = dec.filter(status=Quote.Status.ACCEPTED).count()
            lost = dec.filter(status=Quote.Status.REFUSED).count()
            by_commercial.append(
                {
                    "user_id": seller.id,
                    "name": seller.name,
                    "invoiced": _sum(
                        Invoice.objects.filter(in_period).filter(owned_by(seller.id, "quote__")),
                        "total_ttc",
                    ),
                    "collected": _sum(
                        Payment.objects.filter(
                            status=Payment.Status.CONFIRMED,
                            cancelled_at__isnull=True,
                            paid_on__gte=start,
                            paid_on__lte=end,
                        ).filter(owned_by(seller.id, "invoice__quote__")),
                        "amount",
                    ),
                    "won": won,
                    "conversion_rate": round(won / (won + lost) * 100, 1) if won + lost else None,
                    "open_projects": Project.objects.filter(owner=seller)
                    .exclude(status__in=(Project.Status.CLOSED_WON, Project.Status.CLOSED_LOST))
                    .count(),
                }
            )
        by_commercial.sort(key=lambda r: r["invoiced"], reverse=True)

    overdue_list = [
        {
            "id": i.id,
            "reference": i.reference,
            "client_name": i.client.name,
            "due_date": i.due_date,
            "days_overdue": overdue_days(i, today),
            "balance_due": i.balance_due,
        }
        for i in sorted(overdue, key=lambda i: overdue_days(i, today), reverse=True)[:10]
    ]
    expiring = [
        {
            "id": q.id,
            "reference": q.reference,
            "client_name": q.client.name,
            "valid_until": q.valid_until,
            "total_ttc": q.total_ttc,
        }
        for q in pending.filter(valid_until__lte=today + timedelta(days=7))
        .select_related("client")
        .order_by("valid_until")[:8]
    ]
    upcoming = [
        {
            "id": f.id,
            "project_id": f.project_id,
            "project_reference": f.project.reference,
            "project_title": f.project.title,
            "note": f.note,
            "due_date": f.due_date,
            "late": f.due_date < today,
        }
        for f in follow_ups.filter(due_date__lte=today + timedelta(days=7))
        .select_related("project")
        .order_by("due_date")[:8]
    ]

    activity_qs = (
        AuditLog.objects.filter(action__in=SALES_ACTIONS)
        .select_related("user")
        .order_by("-occurred_at")
    )
    if user.role == Role.COMMERCIAL:
        activity_qs = activity_qs.filter(user=user)
    elif owner_id:
        activity_qs = activity_qs.filter(user_id=owner_id)
    activity = [
        {
            "id": a.id,
            "action": a.action,
            "label": ACTION_LABELS.get(a.action, a.action),
            "user_name": a.user.name if a.user_id else "Client (espace client)",
            "occurred_at": a.occurred_at,
            "reference": (a.after or {}).get("reference") if isinstance(a.after, dict) else None,
        }
        for a in activity_qs[:12]
    ]

    return {
        "period": {
            "key": period if period in (*PERIODS, "ytd") else "12m",
            "start": start,
            "end": end,
        },
        "scope": {"owner_id": scoped_owner, "is_personal": user.role == Role.COMMERCIAL},
        "kpis": kpis,
        "monthly": monthly,
        "sales_series": sales_series(invoices, payments, quotes, today, group),
        "pipeline_funnel": pipeline_funnel(invoices, quotes, scoped_owner, start, end),
        "funnel": funnel,
        "quotes_by_status": quotes_by_status,
        "top_clients": top_clients,
        "by_format": by_format,
        "by_channel": by_channel,
        "by_daypart": by_daypart,
        "payment_methods": payment_methods,
        "aging": aging,
        "by_commercial": by_commercial,
        "overdue_invoices": overdue_list,
        "expiring_quotes": expiring,
        "upcoming_follow_ups": upcoming,
        "recent_activity": activity,
    }
