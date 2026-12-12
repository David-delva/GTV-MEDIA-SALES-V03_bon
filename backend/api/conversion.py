"""Conversion d'une demande visiteur en projet interne (R1).

* fiche entreprise unique : la demande est rattachée à un ``Client`` existant (choisi, déjà lié,
  ou de même nom) ou à un client créé à partir de l'annonceur et du contact ;
* le projet reprend le brief (dates, budget) et le plan du visiteur devient la première
  simulation enregistrée (prix relus dans la grille active ; options disparues ignorées) ;
* la demande passe « En qualification » et pointe vers le projet ;
* le demandeur est invité dans l'espace client de la fiche (GTV vient de valider l'entreprise) :
  invitation à activer son accès, ou « accès accordé » s'il a déjà un compte.
"""

from datetime import date
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models.functions import Lower
from django.shortcuts import get_object_or_404

from core.audit import write_audit
from core.errors import AppError
from core.references import next_reference
from crm.assignment import auto_assign, notify_foreign_project
from crm.models import Client
from pricing.services import get_default_rate_card
from projects.models import Project
from projects.services import _rate_lines_by_key, save_simulation
from quotes.models import QuoteRequest

QS = QuoteRequest.Status


def _parse_date(value) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except TypeError, ValueError:
        return None


def _parse_amount(value) -> Decimal | None:
    try:
        amount = Decimal(str(value)) if value not in (None, "") else None
    except InvalidOperation, ValueError:
        return None
    return amount if amount is None or amount >= 0 else None


def _resolve_client(qr: QuoteRequest, client_id) -> tuple[Client, bool]:
    advertiser, contact = qr.advertiser, qr.contact
    if client_id:
        client = Client.objects.filter(pk=client_id, is_active=True).first()
        if client is None:
            raise AppError(400, "INVALID_CLIENT", "Client introuvable ou inactif.")
        return client, False
    if advertiser.client_id:
        return advertiser.client, False
    name = advertiser.company_name.strip()
    existing = Client.objects.annotate(lname=Lower("name")).filter(lname=name.lower()).first()
    if existing:
        return existing, False
    client = Client.objects.create(
        name=name[:150],
        sector=advertiser.sector_code,
        legal_name=name[:200],
        city=advertiser.city,
        country=advertiser.country or "Gabon",
        tax_id=advertiser.tax_id,
        email=contact.email,
        phone=contact.phone,
        full_name=contact.full_name,
        consent_marketing=contact.consent_marketing,
    )
    return client, True


# Refus de l'invitation -> code renvoyé au commercial (la transformation, elle, aboutit).
_INVITE_REFUSALS = {
    "ALREADY_MEMBER": "member",  # c'est déjà le compte de cette entreprise
    "PORTAL_USER_DISABLED": "disabled",  # personne désactivée
    "CLIENT_HAS_ACCOUNT": "company_has_account",  # l'entreprise a déjà un autre compte
    "EMAIL_USED_ELSEWHERE": "email_elsewhere",  # l'adresse est le compte d'une autre entreprise
}


def invite_requester(
    client: Client, email: str | None, full_name: str, *, user, request
) -> tuple[str, str | None]:
    """Ouvre l'espace client au demandeur (une entreprise = un compte, une adresse = une entreprise).
    Retourne ``(code, alerte pour le commercial)`` : ``invited`` (e-mail envoyé), ``none`` (pas
    d'e-mail) ou l'un des refus de ``_INVITE_REFUSALS``."""
    from portal import accounts  # import tardif : portal importe quotes, qui importe api

    if not email:
        return "none", None
    try:
        accounts.invite(client, email, full_name or "", staff=user, request=request)
    except AppError as exc:
        if exc.code not in _INVITE_REFUSALS:
            raise
        code = _INVITE_REFUSALS[exc.code]
        return code, (None if code == "member" else exc.message)
    return "invited", None


@transaction.atomic
def convert_visitor_request(reference: str, data: dict, *, user, request) -> tuple[Project, int]:
    """Retourne ``(projet, nombre de lignes du plan ignorées)``. ``projet.requester_access`` et
    ``projet.requester_warning`` portent le résultat de l'invitation du demandeur (``invite_requester``)."""
    qr = get_object_or_404(
        QuoteRequest.objects.select_for_update(of=("self",)).select_related(
            "advertiser", "contact"
        ),
        reference=reference,
        deleted_at__isnull=True,
    )
    if qr.project_id:
        raise AppError(409, "ALREADY_CONVERTED", "Cette demande a déjà été transformée en projet.")
    if qr.status in (QS.REFUSE, QS.CLOS, QS.EXPIRE):
        raise AppError(409, "REQUEST_CLOSED", "Cette demande est close.")

    client, created = _resolve_client(qr, data.get("client_id"))
    # complète la fiche existante sans écraser ce que GTV a déjà saisi
    for field, value in (
        ("email", qr.contact.email),
        ("phone", qr.contact.phone),
        ("city", qr.advertiser.city),
        ("tax_id", qr.advertiser.tax_id),
        ("full_name", qr.contact.full_name),
    ):
        if value and not getattr(client, field):
            setattr(client, field, value)
    client.save()
    if qr.advertiser.client_id != client.id:
        qr.advertiser.client = client
        qr.advertiser.save(update_fields=["client"])

    brief = qr.campaign_brief or {}
    start, end = _parse_date(brief.get("period_start")), _parse_date(brief.get("period_end"))
    if start and end and end < start:
        start, end = end, start
    rate_card = get_default_rate_card()
    title = (data.get("title") or "").strip() or f"{client.name} — campagne ({qr.reference})"
    project = Project.objects.create(
        reference=next_reference(Project, "PRJ"),
        title=title[:200],
        client=client,
        owner=user,
        rate_card=rate_card,
        campaign_start=start,
        campaign_end=end,
        budget_target=_parse_amount(brief.get("budget_ht")),
    )
    auto_assign(client, user)
    notify_foreign_project(project)
    qr.project = project
    if qr.status in (QS.SOUMISE, QS.ACCUSE_RECU, QS.BROUILLON):
        qr.status = QS.EN_QUALIFICATION
    if qr.assigned_to_id is None:
        qr.assigned_to = user
    qr.save(update_fields=["project", "status", "assigned_to"])

    rate_lines = _rate_lines_by_key(rate_card)
    lines, skipped = [], 0
    for item in (qr.plan_snapshot or {}).get("plan", []):
        key = (str(item.get("format_id")), item.get("daypart"), item.get("channel"))
        if key not in rate_lines or int(item.get("quantity") or 0) < 1:
            skipped += 1
            continue
        lines.append(
            {
                "format_id": key[0],
                "daypart": key[1],
                "channel": key[2],
                "quantity": int(item["quantity"]),
                "discount_pct": Decimal(0),
                "is_locked": False,
            }
        )
    if lines:
        save_simulation(
            project.id,
            {"lines": lines, "label": f"Plan du visiteur ({qr.reference})"},
            user=user,
            request=request,
        )
    project.requester_access, project.requester_warning = invite_requester(
        client, qr.contact.email, qr.contact.full_name, user=user, request=request
    )
    write_audit(
        "VISITOR_REQUEST_CONVERTED",
        entity="quote_request",
        entity_id=qr.id,
        user=user,
        request=request,
        after={
            "reference": qr.reference,
            "project": project.reference,
            "client": client.name,
            "client_created": created,
            "plan_lines": len(lines),
            "skipped": skipped,
            "requester_access": project.requester_access,
        },
    )
    return project, skipped
