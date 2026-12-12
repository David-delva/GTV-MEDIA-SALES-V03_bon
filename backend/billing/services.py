"""Facturation (R3, R4) : émission de facture, avoir, paiement (client ou GTV), annulation."""

from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import QuerySet, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone

from accounts.models import Role, accessible_owner_ids
from core import settings_store
from core.audit import write_audit
from core.errors import AppError
from core.references import next_reference
from quotes import booking, notifications
from quotes.models import Quote
from quotes.sales import (
    _queue_document_email,
    cancel_locked_order,
    ensure_can_write_quote,
    get_visible_quote,
    owned_by,
)

from . import pdf
from .models import Invoice, InvoiceLine, Payment

IS = Invoice.Status


def billing_missing(client) -> list[str]:
    """Champs de facturation obligatoires manquants sur la fiche client."""
    return [
        settings_store.BILLING_REQUIRED_FIELD_LABELS[field]
        for field in settings_store.required_billing_fields()
        if not (getattr(client, field) or "").strip()
    ]


def visible_invoices(user) -> QuerySet[Invoice]:
    qs = Invoice.objects.select_related(
        "client", "quote", "quote__project", "original_invoice", "created_by"
    ).prefetch_related("credit_notes")
    if user.role == Role.COMMERCIAL:
        qs = qs.filter(owned_by(accessible_owner_ids(user), "quote__"))
    return qs


def visible_payments(user) -> QuerySet[Payment]:
    qs = Payment.objects.select_related(
        "invoice", "invoice__client", "received_by", "validated_by", "cancelled_by"
    )
    if user.role == Role.COMMERCIAL:
        qs = qs.filter(owned_by(accessible_owner_ids(user), "invoice__quote__"))
    return qs


def get_visible_invoice(user, invoice_id, *, for_update: bool = False) -> Invoice:
    qs = visible_invoices(user)
    if for_update:
        qs = qs.select_for_update(of=("self",))
    return get_object_or_404(qs, pk=invoice_id)


def ensure_can_write_invoice(user, invoice: Invoice) -> None:
    if user.role == Role.ADMIN:
        return
    owner = invoice.quote.owner if invoice.quote_id else None
    if (
        user.role == Role.COMMERCIAL
        and owner is not None
        and owner.id in accessible_owner_ids(user, write=True)
    ):
        return
    raise AppError(403, "FORBIDDEN", "Accès refusé")


def recompute_invoice(invoice: Invoice) -> None:
    """``amount_paid`` et ``status`` dérivés des paiements validés et des avoirs."""
    paid = invoice.payments.filter(
        status=Payment.Status.CONFIRMED, cancelled_at__isnull=True
    ).aggregate(s=Sum("amount"))["s"] or Decimal(0)
    credited = -(invoice.credit_notes.aggregate(s=Sum("total_ttc"))["s"] or Decimal(0))
    net_due = max(Decimal(0), invoice.total_ttc - credited)
    if invoice.status == IS.CANCELLED or (
        invoice.kind == Invoice.Kind.INVOICE and net_due == 0 and credited > 0
    ):
        status = IS.CANCELLED
    elif paid >= net_due:
        status = IS.PAID
    elif paid > 0:
        status = IS.PARTIALLY_PAID
    else:
        status = IS.ISSUED
    invoice.amount_paid = paid
    invoice.status = status
    invoice.save(update_fields=["amount_paid", "status"])


def _email_invoice(invoice: Invoice, template: str, extra_payload: dict) -> None:
    email = invoice.billing_snapshot.get("email")
    if not email:
        return
    _queue_document_email(
        template,
        email,
        {
            "company": invoice.billing_snapshot.get("name", ""),
            "reference": invoice.reference,
            "total_ttc": str(invoice.total_ttc),
            **extra_payload,
        },
        f"{invoice.reference}.pdf",
        pdf.invoice_pdf,
        Invoice,
        invoice.id,
    )


@transaction.atomic
def create_invoice_from_quote(quote_id, *, user, request, notes: str | None = None) -> Invoice:
    quote = get_visible_quote(user, quote_id, for_update=True)
    ensure_can_write_quote(user, quote)
    if quote.status != Quote.Status.ACCEPTED:
        raise AppError(409, "QUOTE_NOT_ACCEPTED", "Seul un devis accepté peut être facturé.")
    if quote.invoices.filter(kind=Invoice.Kind.INVOICE).exclude(status=IS.CANCELLED).exists():
        raise AppError(409, "INVOICE_EXISTS", "Ce devis a déjà une facture en cours.")
    booking.ensure_scheduled_if_limited(quote)
    client = quote.client
    if not client.is_active:
        raise AppError(409, "CLIENT_INACTIVE", "Impossible de facturer un client désactivé.")
    missing = billing_missing(client)
    if missing:
        raise AppError(
            400,
            "BILLING_INFO_MISSING",
            f"Complétez la fiche client avant de facturer : {', '.join(missing)}.",
        )
    today = timezone.localdate()
    invoice = Invoice.objects.create(
        reference=next_reference(Invoice, "FAC"),
        kind=Invoice.Kind.INVOICE,
        client=client,
        quote=quote,
        issue_date=today,
        due_date=today + timedelta(days=settings_store.payment_terms_days()),
        currency=quote.currency,
        total_ht=quote.total_ht,
        tva_rate=quote.tva_rate,
        total_tva=quote.total_tva,
        total_ttc=quote.total_ttc,
        billing_snapshot=pdf.client_info(client),
        seller_snapshot=settings_store.company_info(),
        notes=(notes or "").strip() or None,
        created_by=user,
    )
    InvoiceLine.objects.bulk_create(
        [
            InvoiceLine(
                invoice=invoice,
                label=pdf.line_label(line),
                quantity=line.quantity,
                unit_price_ht=line.unit_price_ht,
                discount_pct=line.discount_pct,
                total_ht=line.total_ht,
                sort_order=index,
            )
            for index, line in enumerate(quote.lines.all())
        ]
    )
    write_audit(
        "INVOICE_ISSUED",
        entity="invoice",
        entity_id=invoice.id,
        user=user,
        request=request,
        after={
            "reference": invoice.reference,
            "quote": quote.reference,
            "total_ttc": str(invoice.total_ttc),
        },
    )
    return invoice


@transaction.atomic
def send_invoice(invoice_id, *, user, request) -> tuple[Invoice, bool]:
    """Envoie (ou renvoie) la facture au client avec son PDF. Retourne ``(facture, e-mail_envoyé)`` :
    sans adresse e-mail, la facture est marquée remise en main propre et rien n'est expédié."""
    invoice = get_visible_invoice(user, invoice_id, for_update=True)
    ensure_can_write_invoice(user, invoice)
    if invoice.status == IS.CANCELLED:
        raise AppError(
            409, "INVOICE_NOT_SENDABLE", "Une facture annulée ne peut plus être envoyée."
        )
    emailed = bool(invoice.billing_snapshot.get("email"))
    if invoice.kind == Invoice.Kind.CREDIT_NOTE:
        _email_invoice(
            invoice,
            notifications.CREDIT_NOTE_ISSUED,
            {"original": invoice.original_invoice.reference},
        )
    else:
        _email_invoice(
            invoice, notifications.INVOICE_ISSUED, {"due_date_label": pdf.fdate(invoice.due_date)}
        )
    invoice.sent_at = timezone.now()
    invoice.save(update_fields=["sent_at"])
    write_audit(
        "INVOICE_SENT",
        entity="invoice",
        entity_id=invoice.id,
        user=user,
        request=request,
        after={"reference": invoice.reference, "emailed": emailed},
    )
    return invoice, emailed


@transaction.atomic
def create_credit_note(
    invoice_id,
    reason: str,
    *,
    user,
    request,
    cancel_order: bool = False,
    amount_ttc: Decimal | None = None,
) -> Invoice:
    """Avoir total ou partiel sur une facture (y compris déjà encaissée).

    Un avoir total passe la facture à ``CANCELLED`` ; un avoir partiel réduit le reste dû et
    met à jour le statut sans annuler les paiements encaissés.
    """
    invoice = get_visible_invoice(user, invoice_id, for_update=True)
    if invoice.kind != Invoice.Kind.INVOICE:
        raise AppError(
            409, "NOT_AN_INVOICE", "Un avoir ne peut pas être annulé par un autre avoir."
        )
    if invoice.status == IS.CANCELLED:
        raise AppError(409, "ALREADY_CANCELLED", "Cette facture est déjà annulée par un avoir.")

    already_credited = -(invoice.credit_notes.aggregate(s=Sum("total_ttc"))["s"] or Decimal(0))
    remaining_creditable = invoice.total_ttc - already_credited
    if remaining_creditable <= 0:
        raise AppError(409, "ALREADY_CANCELLED", "Cette facture a déjà été entièrement créditée.")

    target_ttc = remaining_creditable if amount_ttc is None else Decimal(str(amount_ttc))
    if target_ttc <= 0 or target_ttc > remaining_creditable:
        raise AppError(
            400,
            "AMOUNT_EXCEEDS_INVOICE",
            f"Le montant de l'avoir dépasse le montant créditable ({pdf.money(remaining_creditable, invoice.currency)}).",
        )
    is_full_credit = target_ttc == remaining_creditable
    if cancel_order and not is_full_credit:
        raise AppError(
            400,
            "PARTIAL_CREDIT_CANNOT_CANCEL_ORDER",
            "Seul un avoir couvrant le solde total de la facture peut annuler la commande.",
        )

    today = timezone.localdate()
    if already_credited == 0 and is_full_credit:
        credit_ht = -invoice.total_ht
        credit_tva = -invoice.total_tva
        credit_ttc = -invoice.total_ttc
        credit_lines_spec = [
            (
                line.label,
                line.quantity,
                line.unit_price_ht,
                line.discount_pct,
                -line.total_ht,
                line.sort_order,
            )
            for line in invoice.lines.all()
        ]
    else:
        credit_ttc = -target_ttc
        if invoice.total_ttc > 0:
            credit_ht = -(invoice.total_ht * target_ttc / invoice.total_ttc).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
        else:
            credit_ht = Decimal("0.00")
        credit_tva = credit_ttc - credit_ht
        credit_lines_spec = [
            (
                f"Avoir partiel sur {invoice.reference} — {reason.strip()}",
                1,
                credit_ht,
                Decimal(0),
                credit_ht,
                0,
            )
        ]

    credit = Invoice.objects.create(
        reference=next_reference(Invoice, "AV"),
        kind=Invoice.Kind.CREDIT_NOTE,
        client=invoice.client,
        quote=invoice.quote,
        original_invoice=invoice,
        issue_date=today,
        due_date=today,
        currency=invoice.currency,
        total_ht=credit_ht,
        tva_rate=invoice.tva_rate,
        total_tva=credit_tva,
        total_ttc=credit_ttc,
        billing_snapshot=invoice.billing_snapshot,
        seller_snapshot=invoice.seller_snapshot,
        notes=f"Motif : {reason.strip()}",
        created_by=user,
        status=IS.PAID,  # un avoir n'attend aucun encaissement
    )
    InvoiceLine.objects.bulk_create(
        [
            InvoiceLine(
                invoice=credit,
                label=label,
                quantity=qty,
                unit_price_ht=unit_ht,
                discount_pct=disc,
                total_ht=line_ht,
                sort_order=order,
            )
            for label, qty, unit_ht, disc, line_ht, order in credit_lines_spec
        ]
    )
    if is_full_credit:
        invoice.status = IS.CANCELLED
        invoice.save(update_fields=["status"])
        # Rejeter les éventuelles déclarations en attente sans toucher aux paiements confirmés.
        for pending in invoice.payments.filter(status=Payment.Status.PENDING):
            pending.status = Payment.Status.CANCELLED
            pending.cancelled_at = timezone.now()
            pending.cancelled_by = user
            pending.cancel_reason = f"Facture annulée par avoir {credit.reference}"
            pending.save(update_fields=["status", "cancelled_at", "cancelled_by", "cancel_reason"])
    else:
        recompute_invoice(invoice)

    if cancel_order:
        if invoice.quote_id is None:
            raise AppError(409, "NOT_AN_ORDER", "Cette facture n'est rattachée à aucune commande.")
        quote = Quote.objects.select_for_update().get(pk=invoice.quote_id)
        cancel_locked_order(quote, reason, user=user, request=request)
    write_audit(
        "CREDIT_NOTE_ISSUED",
        entity="invoice",
        entity_id=credit.id,
        user=user,
        request=request,
        after={
            "reference": credit.reference,
            "original": invoice.reference,
            "reason": reason.strip(),
            "total_ttc": str(credit.total_ttc),
            "partial": not is_full_credit,
        },
    )
    _email_invoice(credit, notifications.CREDIT_NOTE_ISSUED, {"original": invoice.reference})
    if credit.billing_snapshot.get("email"):
        credit.sent_at = timezone.now()
        credit.save(update_fields=["sent_at"])
    return credit


def _ensure_payable(invoice: Invoice) -> None:
    if invoice.kind != Invoice.Kind.INVOICE or invoice.status == IS.CANCELLED:
        raise AppError(409, "INVOICE_NOT_PAYABLE", "Cette pièce n'attend pas de paiement.")
    if invoice.status == IS.PAID or invoice.balance_due <= 0:
        raise AppError(409, "INVOICE_ALREADY_PAID", "Cette facture est déjà entièrement payée.")


def _send_receipt_email(
    invoice: Invoice, payment: Payment, *, background_email: bool = False
) -> None:
    email = invoice.billing_snapshot.get("email")
    if email:
        _queue_document_email(
            notifications.PAYMENT_RECEIVED,
            email,
            {
                "company": invoice.billing_snapshot.get("name", ""),
                "reference": payment.reference,
                "invoice_reference": invoice.reference,
                "amount": str(payment.amount),
                "remaining": str(invoice.balance_due),
            },
            f"{payment.reference}.pdf",
            pdf.receipt_pdf,
            Payment,
            payment.id,
            background=background_email,
        )


def _create_payment(
    invoice: Invoice,
    data: dict,
    *,
    user,
    request,
    status: str = Payment.Status.CONFIRMED,
    background_email: bool = False,
) -> Payment:
    """Reçu numéroté, recalcul éventuel de la facture, journal et envoi du reçu si validé."""
    now = timezone.now()
    confirmed = status == Payment.Status.CONFIRMED
    payment = Payment.objects.create(
        reference=next_reference(Payment, "REC"),
        invoice=invoice,
        status=status,
        amount=data["amount"],
        paid_on=data["paid_on"],
        method=data["method"],
        transaction_ref=(data.get("transaction_ref") or "").strip() or None,
        notes=(data.get("notes") or "").strip() or None,
        received_by=user,
        validated_at=now if confirmed else None,
        validated_by=user if confirmed else None,
    )
    if confirmed:
        recompute_invoice(invoice)
        _send_receipt_email(invoice, payment, background_email=background_email)
    write_audit(
        "PAYMENT_RECORDED" if confirmed else "PAYMENT_DECLARED_BY_CLIENT",
        entity="payment",
        entity_id=payment.id,
        user=user,
        request=request,
        after={
            "reference": payment.reference,
            "invoice": invoice.reference,
            "amount": str(payment.amount),
            "method": payment.method,
            "status": payment.status,
        },
    )
    return payment


@transaction.atomic
def record_payment(invoice_id, data: dict, *, user, request) -> Payment:
    """Saisie directe par GTV (encaissement confirmé par un administrateur)."""
    invoice = get_visible_invoice(user, invoice_id, for_update=True)
    ensure_can_write_invoice(user, invoice)
    _ensure_payable(invoice)
    if data["paid_on"] > timezone.localdate():
        raise AppError(400, "INVALID_DATE", "La date du paiement ne peut pas être dans le futur.")
    if data["paid_on"] < invoice.issue_date - timedelta(days=365):
        raise AppError(400, "INVALID_DATE", "Date de paiement incohérente avec la facture.")
    balance = invoice.balance_due
    if data["amount"] > balance:
        raise AppError(
            400,
            "AMOUNT_EXCEEDS_BALANCE",
            f"Le montant dépasse le reste à payer ({pdf.money(balance, invoice.currency)}).",
        )
    return _create_payment(
        invoice, data, user=user, request=request, status=Payment.Status.CONFIRMED
    )


@transaction.atomic
def pay_invoice_by_client(client, invoice_id, data: dict, *, request) -> Payment:
    """Déclaration d'un paiement (total ou acompte) depuis l'espace client.

    Le paiement reste en attente de validation comptable (``PENDING``) : ni le statut de la
    facture ni l'émission du reçu officiel ne sont effectifs avant confirmation par GTV.
    """
    invoice = get_object_or_404(
        Invoice.objects.select_for_update().prefetch_related("credit_notes"),
        pk=invoice_id,
        client=client,
    )
    _ensure_payable(invoice)
    balance = invoice.balance_due
    pending_total = invoice.payments.filter(
        status=Payment.Status.PENDING, cancelled_at__isnull=True
    ).aggregate(s=Sum("amount"))["s"] or Decimal(0)
    available = max(Decimal(0), balance - pending_total)
    if available <= 0:
        raise AppError(
            409,
            "PAYMENT_ALREADY_PENDING",
            "Un paiement couvrant le reste dû est déjà en attente de validation par GTV.",
        )
    amount = available if data.get("amount") is None else Decimal(str(data["amount"]))
    if amount > available:
        raise AppError(
            400,
            "AMOUNT_EXCEEDS_BALANCE",
            f"Le montant déclaré dépasse le solde restant à couvrir ({pdf.money(available, invoice.currency)}).",
        )
    payment = _create_payment(
        invoice,
        {
            "amount": amount,
            "paid_on": timezone.localdate(),
            "method": data["method"],
            "transaction_ref": data["transaction_ref"],
        },
        user=None,
        request=request,
        status=Payment.Status.PENDING,
        background_email=True,
    )
    owner = invoice.quote.owner if invoice.quote_id else None
    if owner is not None and owner.is_active and owner.email:
        notification = notifications.queue_notification(
            notifications.STAFF_CLIENT_PAYMENT,
            owner.email,
            {
                "company": client.name,
                "reference": invoice.reference,
                "amount": str(payment.amount),
                "method_label": payment.get_method_display(),
                "transaction_ref": payment.transaction_ref,
            },
        )
        transaction.on_commit(lambda: notifications.deliver_in_background(notification.pk))
    return payment


@transaction.atomic
def confirm_payment(payment_id, *, user, request) -> Payment:
    """Validation comptable d'un paiement déclaré depuis l'espace client."""
    payment = get_object_or_404(
        visible_payments(user).select_for_update(of=("self",)), pk=payment_id
    )
    if payment.status != Payment.Status.PENDING or payment.cancelled_at is not None:
        raise AppError(409, "PAYMENT_NOT_PENDING", "Seul un paiement en attente peut être validé.")
    invoice = (
        Invoice.objects.select_for_update()
        .prefetch_related("credit_notes")
        .get(pk=payment.invoice_id)
    )
    _ensure_payable(invoice)
    if payment.amount > invoice.balance_due:
        raise AppError(
            409,
            "AMOUNT_EXCEEDS_BALANCE",
            f"Le montant dépasse désormais le reste à payer ({pdf.money(invoice.balance_due, invoice.currency)}).",
        )
    payment.status = Payment.Status.CONFIRMED
    payment.validated_at = timezone.now()
    payment.validated_by = user
    payment.save(update_fields=["status", "validated_at", "validated_by"])
    recompute_invoice(invoice)
    _send_receipt_email(invoice, payment)
    write_audit(
        "PAYMENT_CONFIRMED",
        entity="payment",
        entity_id=payment.id,
        user=user,
        request=request,
        after={
            "reference": payment.reference,
            "invoice": invoice.reference,
            "amount": str(payment.amount),
        },
    )
    return payment


@transaction.atomic
def cancel_payment(payment_id, reason: str, *, user, request) -> Payment:
    payment = get_object_or_404(
        visible_payments(user).select_for_update(of=("self",)), pk=payment_id
    )
    if payment.cancelled_at is not None or payment.status == Payment.Status.CANCELLED:
        raise AppError(409, "ALREADY_CANCELLED", "Ce paiement est déjà annulé.")
    payment.status = Payment.Status.CANCELLED
    payment.cancelled_at = timezone.now()
    payment.cancelled_by = user
    payment.cancel_reason = reason.strip()
    payment.save(update_fields=["status", "cancelled_at", "cancelled_by", "cancel_reason"])
    invoice = (
        Invoice.objects.select_for_update()
        .prefetch_related("credit_notes")
        .get(pk=payment.invoice_id)
    )
    recompute_invoice(invoice)
    write_audit(
        "PAYMENT_CANCELLED",
        entity="payment",
        entity_id=payment.id,
        user=user,
        request=request,
        after={
            "reference": payment.reference,
            "invoice": invoice.reference,
            "reason": payment.cancel_reason,
        },
    )
    return payment
