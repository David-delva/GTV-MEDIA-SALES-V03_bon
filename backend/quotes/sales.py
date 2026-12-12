"""Devis officiels (R2) : génération depuis un projet soumis, modification du brouillon, envoi,
décision du client (saisie par GTV ou depuis l'espace client), expiration.

Cycle : DRAFT → SENT → ACCEPTED | REFUSED | EXPIRED ; ACCEPTED → CANCELLED (commande annulée).
 Générer une nouvelle version passe les
versions DRAFT/SENT précédentes à REPLACED (jamais modifiées ni supprimées).

Effets sur le projet : envoi → NEGOTIATION ; acceptation → CLOSED_WON ; refus → CLOSED_LOST.
Une nouvelle version générée sur un projet perdu le rouvre en NEGOTIATION (le client revient
avec une contre-proposition) : ces changements passent par ce service, pas par la matrice
``PATCH /projects/:id/status``.
"""

from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Max, Q, QuerySet
from django.shortcuts import get_object_or_404
from django.utils import timezone

from accounts.models import Role, accessible_owner_ids
from billing import pdf
from core import settings_store
from core.audit import write_audit
from core.errors import AppError
from core.models import TrashItem
from core.references import next_reference
from core.trash import move_to_trash
from crm.models import Client
from pricing.services import get_default_rate_card
from projects.models import Project
from projects.services import _rate_lines_by_key, ensure_can_write, get_visible_project

from . import booking, notifications
from .models import AdBreak, Quote, QuoteLine, QuoteRequest

S = Quote.Status
PS = Project.Status
EDITABLE = (S.DRAFT, S.SENT, S.REFUSED, S.EXPIRED)
_CENT = Decimal("0.01")
_HUNDRED = Decimal(100)


def money(value: Decimal) -> Decimal:
    return Decimal(value).quantize(_CENT, ROUND_HALF_UP)


def portal_url() -> str:
    return f"{settings.PUBLIC_SITE_URL}/espace-client"


# ── visibilité ───────────────────────────────────────────────────────────────


def expire_overdue_quotes() -> int:
    """Passe à EXPIRED les devis envoyés dont la date de validité est dépassée."""
    return Quote.objects.filter(status=S.SENT, valid_until__lt=timezone.localdate()).update(
        status=S.EXPIRED
    )


def official_quotes() -> QuerySet[Quote]:
    """Devis officiels : ceux d'un projet et les devis créés directement pour un client."""
    return Quote.objects.filter(
        Q(project__isnull=False)
        | Q(project__isnull=True, quote_request__isnull=True, client__isnull=False)
    )


def owned_by(user_ids, prefix: str = "") -> Q:
    """Pièces d'un commercial (ou de plusieurs) : devis de ses projets, ou devis directs créés par lui."""
    ids = list(user_ids) if isinstance(user_ids, (list, tuple, set)) else [user_ids]
    return Q(**{f"{prefix}project__owner_id__in": ids}) | Q(
        **{f"{prefix}project__isnull": True, f"{prefix}created_by_id__in": ids}
    )


def visible_quotes(user) -> QuerySet[Quote]:
    """Même périmètre que les projets : un COMMERCIAL ne voit que ses devis (et ceux qu'on lui a délégués)."""
    qs = official_quotes().select_related("client", "project", "project__owner", "created_by")
    if user.role == Role.COMMERCIAL:
        qs = qs.filter(owned_by(accessible_owner_ids(user)))
    return qs


def pending_quotes(user) -> QuerySet[Quote]:
    """Tableau de devis : un devis accepté (avec ou sans projet) passe dans les commandes ;
    les versions remplacées restent consultables depuis le projet."""
    return visible_quotes(user).exclude(status__in=(S.ACCEPTED, S.REPLACED))


def direct_orders(user) -> QuerySet[Quote]:
    """Commandes nées d'un devis sans projet (celles des projets sont listées avec les projets)."""
    return visible_quotes(user).filter(status=S.ACCEPTED, project__isnull=True)


def all_quotes(user) -> QuerySet[Quote]:
    """Fiche client : tous les devis, commandes comprises (hors versions remplacées)."""
    return visible_quotes(user).exclude(status=S.REPLACED)


def get_visible_quote(user, quote_id, *, for_update: bool = False) -> Quote:
    qs = visible_quotes(user)
    if for_update:
        qs = qs.select_for_update(of=("self",))
    return get_object_or_404(qs, pk=quote_id)


def ensure_can_write_quote(user, quote: Quote) -> None:
    if quote.project_id:
        ensure_can_write(user, quote.project)
    elif user.role != Role.ADMIN and not (
        user.role == Role.COMMERCIAL
        and quote.created_by_id in accessible_owner_ids(user, write=True)
    ):
        raise AppError(403, "FORBIDDEN", "Accès refusé")


# ── calculs ──────────────────────────────────────────────────────────────────


def compute_totals(net_lines: list[Decimal], tva: Decimal) -> tuple[Decimal, Decimal, Decimal]:
    total_ht = money(sum(net_lines, Decimal(0)))
    total_tva = money(total_ht * tva / _HUNDRED)
    return total_ht, total_tva, total_ht + total_tva


def line_total(unit: Decimal, quantity: int, discount: Decimal) -> Decimal:
    gross = money(unit * quantity)
    return money(gross * (_HUNDRED - discount) / _HUNDRED)


def refresh_totals(quote: Quote) -> None:
    totals = compute_totals([ln.total_ht for ln in quote.lines.all()], quote.tva_rate)
    quote.total_ht, quote.total_tva, quote.total_ttc = totals


# ── génération ───────────────────────────────────────────────────────────────


@transaction.atomic
def create_quote_from_project(project_id, *, user, request) -> Quote:
    project = get_visible_project(user, project_id, for_update=True)
    ensure_can_write(user, project)
    if settings_store.forbidden_sector(project.client.sector):
        raise AppError(400, "FORBIDDEN_SECTOR", "Ce secteur d'activité n'est pas accepté.")
    if project.status not in (PS.SUBMITTED, PS.NEGOTIATION, PS.CLOSED_LOST):
        raise AppError(
            409, "PROJECT_NOT_SUBMITTED", "Soumettez d'abord le projet pour générer un devis."
        )
    if project.quotes.filter(status=S.ACCEPTED).exists():
        raise AppError(409, "QUOTE_ALREADY_ACCEPTED", "Un devis de ce projet est déjà accepté.")
    simulation = project.simulations.order_by("-created_at").first()
    if simulation is None or not simulation.inputs.get("lines"):
        raise AppError(409, "NO_PLAN", "Aucun plan média enregistré pour ce projet.")

    rate_lines = _rate_lines_by_key(project.rate_card)
    prepared = []
    for item in simulation.inputs["lines"]:
        rate_line = rate_lines.get((str(item["format_id"]), item["daypart"], item["channel"]))
        if rate_line is None:
            raise AppError(
                409,
                "INVALID_SELECTION",
                "Le plan contient une option absente de la grille du projet.",
            )
        discount = min(Decimal(str(item.get("discount_pct") or 0)), rate_line.discount_max_pct)
        quantity = int(item["quantity"])
        prepared.append(
            (rate_line, quantity, discount, line_total(rate_line.gross_price, quantity, discount))
        )

    tva = settings_store.tva_rate()
    total_ht, total_tva, total_ttc = compute_totals([p[3] for p in prepared], tva)
    replaced = list(
        project.quotes.filter(status__in=(S.DRAFT, S.SENT)).values_list("reference", flat=True)
    )
    project.quotes.filter(status__in=(S.DRAFT, S.SENT)).update(status=S.REPLACED)
    version = (project.quotes.aggregate(v=Max("version"))["v"] or 0) + 1
    quote = Quote.objects.create(
        reference=next_reference(Quote, "DEV"),
        project=project,
        client=project.client,
        quote_request=project.quote_requests.filter(deleted_at__isnull=True).first(),
        version=version,
        total_ht=total_ht,
        tva_rate=tva,
        total_tva=total_tva,
        total_ttc=total_ttc,
        currency=settings_store.currency(),
        conditions=settings_store.text_setting("quote_conditions") or None,
        validity_days=settings_store.quote_validity_days(),
        status=S.DRAFT,
        created_by=user,
    )
    start, end = project.campaign_start, project.campaign_end
    if not (start and end and end >= start and (end - start).days < booking.MAX_PERIOD_DAYS):
        start = end = None

    def period(daypart):
        """La période de campagne sert de période de diffusion, si la tranche peut y passer."""
        usable = start and booking.broadcast_days(daypart, start, end)
        return {"start_date": start, "end_date": end} if usable else {}

    asked = _requested_breaks(quote.quote_request)

    QuoteLine.objects.bulk_create(
        [
            QuoteLine(
                quote=quote,
                **period(rate_line.daypart),
                ad_break=asked.get(
                    (str(rate_line.format_id), rate_line.daypart, rate_line.channel)
                ),
                label=rate_line.format.label,
                format=rate_line.format,
                daypart=rate_line.daypart,
                channel=rate_line.channel,
                quantity=quantity,
                unit_price_ht=rate_line.gross_price,
                discount_pct=discount,
                discount_max_pct=rate_line.discount_max_pct,
                total_ht=total,
                sort_order=index,
            )
            for index, (rate_line, quantity, discount, total) in enumerate(prepared)
        ]
    )
    if project.status == PS.CLOSED_LOST:
        project.status = PS.NEGOTIATION
        project.save(update_fields=["status", "updated_at"])
    write_audit(
        "QUOTE_CREATED",
        entity="quote",
        entity_id=quote.id,
        user=user,
        request=request,
        after={
            "reference": quote.reference,
            "project": project.reference,
            "version": version,
            "total_ttc": str(total_ttc),
            "replaced": replaced,
        },
    )
    return quote


def _requested_breaks(quote_request) -> dict:
    """Écrans demandés par le visiteur, repris sur le devis s'ils existent toujours."""
    if quote_request is None:
        return {}
    wanted = {
        (item["format_id"], item["daypart"], item["channel"]): item["ad_break_id"]
        for item in (quote_request.plan_snapshot or {}).get("plan", [])
        if item.get("ad_break_id")
    }
    rows = {str(r.pk): r for r in AdBreak.objects.filter(pk__in=wanted.values(), is_active=True)}
    return {key: rows[pk] for key, pk in wanted.items() if pk in rows}


@transaction.atomic
def create_direct_quote(data: dict, *, user, request) -> Quote:
    """Devis créé directement pour un client, sans projet. Les lignes viennent de la grille active
    (prix et plafond de remise relus ici) ou sont libres (désignation et prix saisis)."""
    client = Client.objects.filter(pk=data["client_id"], is_active=True).first()
    if client is None:
        raise AppError(400, "INVALID_CLIENT", "Client introuvable ou inactif.")
    if settings_store.forbidden_sector(client.sector):
        raise AppError(400, "FORBIDDEN_SECTOR", "Ce secteur d'activité n'est pas accepté.")
    rate_lines = None
    prepared = []
    for index, item in enumerate(data["lines"]):
        quantity, discount = item["quantity"], item.get("discount_pct") or Decimal(0)
        if item.get("format_id"):
            if rate_lines is None:
                rate_lines = _rate_lines_by_key(get_default_rate_card())
            rate = rate_lines.get(
                (str(item["format_id"]), item.get("daypart"), item.get("channel"))
            )
            if rate is None:
                raise AppError(
                    400,
                    "INVALID_SELECTION",
                    "Une ligne ne figure pas dans la grille tarifaire active.",
                )
            if discount > rate.discount_max_pct:
                raise AppError(
                    400,
                    "DISCOUNT_EXCEEDED",
                    f"Remise de {discount} % supérieure au plafond de {rate.discount_max_pct} % "
                    f"pour {rate.format.label}.",
                )
            line = {
                "label": rate.format.label,
                "format": rate.format,
                "daypart": rate.daypart,
                "channel": rate.channel,
                "unit_price_ht": rate.gross_price,
                "discount_max_pct": rate.discount_max_pct,
            }
        else:
            max_discount = (
                _HUNDRED if user.role == Role.ADMIN else settings_store.free_line_discount_max_pct()
            )
            if discount > max_discount:
                raise AppError(
                    400,
                    "DISCOUNT_EXCEEDED",
                    f"Remise de {discount} % supérieure au plafond de {max_discount} % pour une ligne libre.",
                )
            line = {
                "label": item["label"].strip(),
                "unit_price_ht": item["unit_price_ht"],
                "discount_max_pct": max_discount,
            }
        if item.get("ad_break_id"):
            line["ad_break"] = booking.resolve_break(
                item["ad_break_id"], line.get("channel"), line.get("daypart"), line.get("format")
            )
        booking.check_period(
            line.get("daypart"), item.get("start_date"), item.get("end_date"), line.get("ad_break")
        )
        line.update(
            quantity=quantity,
            discount_pct=discount,
            sort_order=index,
            start_date=item.get("start_date"),
            end_date=item.get("end_date"),
            total_ht=line_total(line["unit_price_ht"], quantity, discount),
        )
        prepared.append(line)

    tva = data["tva_rate"] if data.get("tva_rate") is not None else settings_store.tva_rate()
    total_ht, total_tva, total_ttc = compute_totals([ln["total_ht"] for ln in prepared], tva)
    _ensure_amount_fits(total_ttc)
    quote = Quote.objects.create(
        reference=next_reference(Quote, "DEV"),
        client=client,
        subject=data["subject"].strip(),
        total_ht=total_ht,
        tva_rate=tva,
        total_tva=total_tva,
        total_ttc=total_ttc,
        currency=settings_store.currency(),
        conditions=(data.get("conditions") or "").strip()
        or settings_store.text_setting("quote_conditions")
        or None,
        validity_days=data.get("validity_days") or settings_store.quote_validity_days(),
        status=S.DRAFT,
        created_by=user,
    )
    QuoteLine.objects.bulk_create([QuoteLine(quote=quote, **line) for line in prepared])
    write_audit(
        "QUOTE_CREATED",
        entity="quote",
        entity_id=quote.id,
        user=user,
        request=request,
        after={
            "reference": quote.reference,
            "client": client.name,
            "total_ttc": str(total_ttc),
            "direct": True,
        },
    )
    return quote


def _ensure_amount_fits(amount: Decimal) -> None:
    if amount >= Decimal("1e12"):
        raise AppError(400, "AMOUNT_TOO_LARGE", "Le montant du devis dépasse la limite autorisée.")


@transaction.atomic
def update_draft_quote(quote_id, data: dict, *, user, request) -> Quote:
    quote = get_visible_quote(user, quote_id, for_update=True)
    ensure_can_write_quote(user, quote)
    if quote.status not in EDITABLE:
        raise AppError(
            409, "QUOTE_LOCKED", "Un devis accepté ou remplacé ne peut plus être modifié."
        )
    reopened = quote.status != S.DRAFT
    before = {
        "total_ttc": str(quote.total_ttc),
        "tva_rate": str(quote.tva_rate),
        "conditions": quote.conditions,
        "validity_days": quote.validity_days,
    }
    if "tva_rate" in data:
        quote.tva_rate = data["tva_rate"]
    if "conditions" in data:
        quote.conditions = (data["conditions"] or "").strip() or None
    if "validity_days" in data:
        quote.validity_days = data["validity_days"]
    if "lines" in data:
        existing = {ln.id: ln for ln in quote.lines.all()}
        wanted = {item["id"]: item for item in data["lines"]}
        unknown = set(wanted) - set(existing)
        if unknown:
            raise AppError(400, "INVALID_LINE", "Une ligne n'appartient pas à ce devis.")
        if not wanted:
            raise AppError(400, "EMPTY_QUOTE", "Un devis doit garder au moins une ligne.")
        for line_id, line in existing.items():
            if line_id not in wanted:
                move_to_trash(
                    [line],
                    kind=TrashItem.Kind.QUOTE_LINE,
                    label=f"{line.label} — devis {quote.reference}",
                    user=user,
                )
                continue
            item = wanted[line_id]
            if item["discount_pct"] > line.discount_max_pct:
                raise AppError(
                    400,
                    "DISCOUNT_EXCEEDED",
                    f"Remise de {item['discount_pct']} % supérieure au plafond de "
                    f"{line.discount_max_pct} % pour {line.label}.",
                )
            line.quantity = item["quantity"]
            line.discount_pct = item["discount_pct"]
            line.total_ht = line_total(line.unit_price_ht, line.quantity, line.discount_pct)
            line.start_date = item.get("start_date", line.start_date)
            line.end_date = item.get("end_date", line.end_date)
            if "ad_break_id" in item and item["ad_break_id"] != line.ad_break_id:
                line.ad_break = (
                    booking.resolve_break(
                        item["ad_break_id"], line.channel, line.daypart, line.format
                    )
                    if item["ad_break_id"]
                    else None
                )
            booking.check_period(line.daypart, line.start_date, line.end_date, line.ad_break)
            line.save(
                update_fields=[
                    "quantity",
                    "discount_pct",
                    "total_ht",
                    "start_date",
                    "end_date",
                    "ad_break",
                ]
            )
    refresh_totals(quote)
    _ensure_amount_fits(quote.total_ttc)
    fields = ["conditions", "validity_days", "tva_rate", "total_ht", "total_tva", "total_ttc"]
    if reopened:
        # un devis modifié après envoi redevient un brouillon : il faut le renvoyer au client
        quote.status = S.DRAFT
        quote.sent_at = quote.valid_until = quote.client_decision_at = quote.decided_via = None
        quote.decision_reason = None
        fields += [
            "status",
            "sent_at",
            "valid_until",
            "client_decision_at",
            "decided_via",
            "decision_reason",
        ]
        if quote.quote_request_id:
            QuoteRequest.objects.filter(pk=quote.quote_request_id).update(
                status=QuoteRequest.Status.DEVIS_EN_PREPARATION
            )
    quote.save(update_fields=fields)
    write_audit(
        "QUOTE_UPDATED",
        entity="quote",
        entity_id=quote.id,
        user=user,
        request=request,
        before=before,
        after={
            "total_ttc": str(quote.total_ttc),
            "tva_rate": str(quote.tva_rate),
            "conditions": quote.conditions,
            "validity_days": quote.validity_days,
        },
    )
    return quote


# ── envoi et décision ────────────────────────────────────────────────────────


def _document_path(obj) -> str:
    """Adresse du document dans l'espace client (la connexion y est exigée)."""
    from billing.models import Invoice

    if isinstance(obj, Quote):
        return f"/devis/{obj.pk}"
    if isinstance(obj, Invoice):
        return f"/factures/{obj.pk}"
    return "?tab=paiements"


def _queue_document_email(template, recipient, payload, filename, builder, obj_model, obj_id, **_):
    """Notification + PDF joint + lien vers le document dans l'espace client, envoyée APRÈS le
    commit (le document existe alors en base) et sans faire attendre la requête. Aucun lien ne
    connecte directement : un destinataire sans compte reçoit un lien d'activation."""
    notification = notifications.queue_notification(template, recipient, payload)

    def _extra():
        # import tardif : évite un cycle quotes <-> portal
        from portal.accounts import INVITE_HOURS, ensure_document_access

        obj = obj_model.objects.get(pk=obj_id)
        owner = (
            getattr(obj, "client", None) or obj.invoice.client
        )  # un paiement passe par sa facture
        return {
            "portal_url": portal_url(),
            "document_url": f"{portal_url()}{_document_path(obj)}",
            "activation_url": ensure_document_access(owner, recipient),
            "activation_hours": INVITE_HOURS,
            "attachments": [(filename, builder(obj), "application/pdf")],
        }

    transaction.on_commit(lambda: notifications.deliver_in_background(notification.pk, _extra))
    return notification


def quote_recipient(quote: Quote) -> str | None:
    """Devis issu d'une demande : il va à la personne qui l'a faite ; sinon à l'e-mail de la fiche."""
    contact = quote.quote_request.contact if quote.quote_request_id else None
    return (contact.email if contact else None) or quote.client.email


def portal_warning(quote: Quote) -> str | None:
    """Alerte pour le commercial : le destinataire du devis ne pourra pas ouvrir l'espace client."""
    from portal.accounts import access_conflict  # import tardif : évite un cycle quotes <-> portal

    return access_conflict(quote.client, quote_recipient(quote))


@transaction.atomic
def send_quote(quote_id, *, user, request) -> tuple[Quote, bool]:
    """DRAFT → SENT (ou renvoi d'un devis SENT). Retourne ``(devis, e-mail_mis_en_file)`` : sans e-mail client, le devis est
    marqué envoyé (remis en main propre) mais rien n'est expédié."""
    quote = get_visible_quote(user, quote_id, for_update=True)
    ensure_can_write_quote(user, quote)
    if quote.status not in (S.DRAFT, S.SENT):  # SENT : renvoi du même devis (e-mail perdu, relance)
        raise AppError(409, "QUOTE_LOCKED", "Modifiez d'abord ce devis pour pouvoir le renvoyer.")
    booking.ensure_available(quote)
    now = timezone.now()
    quote.status = S.SENT
    quote.sent_at = now
    quote.valid_until = timezone.localdate() + timedelta(days=quote.validity_days)
    quote.approved_by = user
    quote.save(update_fields=["status", "sent_at", "valid_until", "approved_by"])
    project = quote.project
    if project and project.status == PS.SUBMITTED:
        project.status = PS.NEGOTIATION
        project.save(update_fields=["status", "updated_at"])
    if quote.quote_request_id:
        QuoteRequest.objects.filter(pk=quote.quote_request_id).update(
            status=QuoteRequest.Status.DEVIS_ENVOYE
        )
    # Devis issu d'une demande : il va à la personne qui l'a faite, à son nom.
    contact = quote.quote_request.contact if quote.quote_request_id else None
    recipient = quote_recipient(quote)
    emailed = bool(recipient)
    if emailed:
        _queue_document_email(
            notifications.QUOTE_SENT,
            recipient,
            {
                "company": quote.client.name,
                "full_name": contact.full_name if contact else "",
                "reference": quote.reference,
                "total_ttc": str(quote.total_ttc),
                "valid_until_label": pdf.fdate(quote.valid_until),
            },
            f"{quote.reference}.pdf",
            pdf.quote_pdf,
            Quote,
            quote.id,
        )
    write_audit(
        "QUOTE_SENT",
        entity="quote",
        entity_id=quote.id,
        user=user,
        request=request,
        after={
            "reference": quote.reference,
            "valid_until": quote.valid_until.isoformat(),
            "emailed": emailed,
        },
    )
    return quote, emailed


def apply_decision(
    quote: Quote, decision: str, reason: str | None, *, via: str, user=None, request=None
) -> Quote:
    """Décision du client sur un devis verrouillé (``select_for_update``) par l'appelant."""
    if quote.status == S.SENT and quote.valid_until and quote.valid_until < timezone.localdate():
        quote.status = S.EXPIRED
        quote.save(update_fields=["status"])
        raise AppError(409, "QUOTE_EXPIRED", "Ce devis a expiré : demandez une nouvelle version.")
    if quote.status == S.EXPIRED:
        raise AppError(409, "QUOTE_EXPIRED", "Ce devis a expiré : demandez une nouvelle version.")
    if quote.status != S.SENT:
        raise AppError(409, "QUOTE_NOT_PENDING", "Ce devis n'attend pas de décision.")
    accepted = decision == "ACCEPT"
    if not accepted and not (reason or "").strip() and via == Quote.DecidedVia.PORTAL:
        raise AppError(400, "REASON_REQUIRED", "Indiquez le motif du refus.")
    quote.status = S.ACCEPTED if accepted else S.REFUSED
    quote.client_decision_at = timezone.now()
    quote.decision_reason = (reason or "").strip() or None
    quote.decided_via = via
    quote.save(update_fields=["status", "client_decision_at", "decision_reason", "decided_via"])

    project = (
        Project.objects.select_for_update().get(pk=quote.project_id) if quote.project_id else None
    )
    if project:
        project.status = PS.CLOSED_WON if accepted else PS.CLOSED_LOST
        project.save(update_fields=["status", "updated_at"])
    if quote.quote_request_id:
        QuoteRequest.objects.filter(pk=quote.quote_request_id).update(
            status=QuoteRequest.Status.ACCEPTE if accepted else QuoteRequest.Status.REFUSE
        )
    write_audit(
        "QUOTE_ACCEPTED" if accepted else "QUOTE_REFUSED",
        entity="quote",
        entity_id=quote.id,
        user=user,
        request=request,
        after={"reference": quote.reference, "via": via, "reason": quote.decision_reason},
    )
    owner = project.owner if project else quote.created_by
    if via == Quote.DecidedVia.PORTAL and owner and owner.email:
        notification = notifications.queue_notification(
            notifications.STAFF_QUOTE_DECISION,
            owner.email,
            {
                "company": quote.client.name,
                "reference": quote.reference,
                "decision": quote.status,
                "reason": quote.decision_reason,
            },
        )
        transaction.on_commit(lambda: notifications.deliver_in_background(notification.pk))
    return quote


@transaction.atomic
def staff_decide(quote_id, decision: str, reason: str | None, *, user, request) -> Quote:
    quote = get_visible_quote(user, quote_id, for_update=True)
    ensure_can_write_quote(user, quote)
    return apply_decision(
        quote, decision, reason, via=Quote.DecidedVia.STAFF, user=user, request=request
    )


@transaction.atomic
def schedule_order(quote_id, lines: list[dict], *, user, request) -> Quote:
    """Programme (ou reprogramme) la diffusion d'une commande : dates et écran seulement, les
    quantités et les prix acceptés ne changent pas. Refusé si le créneau choisi est complet."""
    quote = get_visible_quote(user, quote_id, for_update=True)
    ensure_can_write_quote(user, quote)
    if quote.status != S.ACCEPTED:
        raise AppError(409, "NOT_AN_ORDER", "Seule une commande (devis accepté) se programme.")
    existing = {ln.id: ln for ln in quote.lines.select_related("ad_break", "format")}
    before, after = [], []
    for item in lines:
        line = existing.get(item["id"])
        if line is None or not line.channel:
            raise AppError(400, "INVALID_LINE", "Cette ligne ne se programme pas sur ce devis.")
        old = (line.start_date, line.end_date, line.ad_break_id)
        start, end = item.get("start_date"), item.get("end_date")
        break_id = item.get("ad_break_id")
        if (start, end, break_id) == old:
            continue
        if break_id != line.ad_break_id:
            line.ad_break = (
                booking.resolve_break(break_id, line.channel, line.daypart, line.format)
                if break_id
                else None
            )
        if line.ad_break_id and not start:
            raise AppError(400, "INVALID_PERIOD", "Un horaire exige les dates de diffusion.")
        line.start_date, line.end_date = start, end
        booking.check_period(line.daypart, start, end, line.ad_break)
        line.save(update_fields=["start_date", "end_date", "ad_break"])
        before.append(
            {"line": line.label, "start": str(old[0]), "end": str(old[1]), "ad_break": str(old[2])}
        )
        after.append(
            {"line": line.label, "start": str(start), "end": str(end), "ad_break": str(break_id)}
        )
    if not after:
        return quote
    booking.ensure_available(quote)  # une erreur annule toute la programmation
    write_audit(
        "ORDER_SCHEDULED",
        entity="quote",
        entity_id=quote.id,
        user=user,
        request=request,
        before={"lines": before},
        after={"reference": quote.reference, "lines": after},
    )
    return quote


def cancel_locked_order(quote: Quote, reason: str, *, user, request) -> Quote:
    """Commande annulée (devis verrouillé par l'appelant) : ses places sont rendues."""
    if quote.status != S.ACCEPTED:
        raise AppError(409, "NOT_AN_ORDER", "Seule une commande (devis accepté) peut être annulée.")
    if quote.invoices.filter(kind="INVOICE").exclude(status="CANCELLED").exists():
        raise AppError(
            409,
            "INVOICE_EXISTS",
            "Cette commande a une facture en cours : annulez-la d'abord par un avoir.",
        )
    quote.status = S.CANCELLED
    quote.cancelled_at = timezone.now()
    quote.cancel_reason = reason.strip()
    quote.save(update_fields=["status", "cancelled_at", "cancel_reason"])
    if quote.project_id:
        Project.objects.filter(pk=quote.project_id, status=PS.CLOSED_WON).update(
            status=PS.CLOSED_LOST, updated_at=timezone.now()
        )
    if quote.quote_request_id:
        QuoteRequest.objects.filter(pk=quote.quote_request_id).update(
            status=QuoteRequest.Status.REFUSE
        )
    write_audit(
        "ORDER_CANCELLED",
        entity="quote",
        entity_id=quote.id,
        user=user,
        request=request,
        after={"reference": quote.reference, "reason": quote.cancel_reason},
    )
    return quote


@transaction.atomic
def cancel_order(quote_id, reason: str, *, user, request) -> Quote:
    return cancel_locked_order(
        get_visible_quote(user, quote_id, for_update=True), reason, user=user, request=request
    )


@transaction.atomic
def delete_quote(quote_id, *, user, request) -> None:
    """Supprime un devis. Un devis accepté est une commande (et peut être facturé) ; une version
    remplacée fait partie de l'historique des propositions : ni l'un ni l'autre ne se supprime."""
    quote = get_visible_quote(user, quote_id, for_update=True)
    ensure_can_write_quote(user, quote)
    if quote.status in (S.ACCEPTED, S.CANCELLED) or quote.invoices.exists():
        raise AppError(
            409, "QUOTE_LOCKED", "Un devis accepté, annulé ou facturé ne peut pas être supprimé."
        )
    if quote.status == S.REPLACED:
        raise AppError(
            409, "QUOTE_LOCKED", "Une version remplacée est conservée dans l'historique du projet."
        )
    snapshot = {
        "reference": quote.reference,
        "status": quote.status,
        "total_ttc": str(quote.total_ttc),
        "client": quote.client.name if quote.client_id else None,
    }
    request_id, project = quote.quote_request_id, quote.project
    quote_id_value = quote.id
    label = f"{quote.reference} — {snapshot['client'] or quote.title}"
    item = move_to_trash(
        [quote, *quote.lines.all()], kind=TrashItem.Kind.QUOTE, label=label, user=user
    )
    changes = {}
    if request_id:
        request_row = QuoteRequest.objects.filter(
            pk=request_id,
            status__in=(
                QuoteRequest.Status.DEVIS_EN_PREPARATION,
                QuoteRequest.Status.DEVIS_ENVOYE,
                QuoteRequest.Status.AJUSTEMENT_DEMANDE,
            ),
        ).first()
        if request_row:
            changes["request"] = {
                "before": request_row.status,
                "after": QuoteRequest.Status.EN_QUALIFICATION,
            }
            request_row.status = QuoteRequest.Status.EN_QUALIFICATION
            request_row.save(update_fields=["status"])
    if (
        project
        and project.status == PS.NEGOTIATION
        and not project.quotes.exclude(status=S.REPLACED).exists()
    ):
        changes["project"] = {"before": project.status, "after": PS.SUBMITTED}
        project.status = PS.SUBMITTED
        project.save(update_fields=["status", "updated_at"])
    if changes:
        item.extra = changes
        item.save(update_fields=["extra"])
    write_audit(
        "QUOTE_DELETED",
        entity="quote",
        entity_id=quote_id_value,
        user=user,
        request=request,
        before=snapshot,
    )


@transaction.atomic
def create_quote_from_visitor_request(
    reference: str, data: dict, *, user, request
) -> tuple[Quote, int]:
    """Demande visiteur → devis (brouillon) : fiche client, dossier interne et lignes du plan."""
    from api.conversion import convert_visitor_request  # import tardif : api importe quotes

    project, skipped = convert_visitor_request(reference, data, user=user, request=request)
    project.status = PS.SUBMITTED
    project.save(update_fields=["status", "updated_at"])
    try:
        quote = create_quote_from_project(project.id, user=user, request=request)
    except AppError as exc:
        if exc.code == "NO_PLAN":
            raise AppError(
                409,
                "NO_PLAN",
                "Cette demande ne contient aucun format exploitable : "
                "ouvrez la commande pour composer le plan média.",
            ) from exc
        raise
    QuoteRequest.objects.filter(pk=quote.quote_request_id).update(
        status=QuoteRequest.Status.DEVIS_EN_PREPARATION
    )
    quote.requester_access, quote.requester_warning = (
        project.requester_access,
        project.requester_warning,
    )
    return quote, skipped
