"""Facturation (R3, R4) : factures, avoirs, paiements et reçus.

Règles comptables appliquées ici, au niveau du modèle (et pas seulement dans les vues) :

* une facture ou un avoir ne se modifie JAMAIS après émission : seuls ``status`` et
  ``amount_paid`` (dérivés des paiements) peuvent changer ; aucune suppression ;
* une erreur se corrige par un AVOIR (``kind = CREDIT_NOTE``, montants négatifs) ;
* un paiement ne se supprime pas : il peut être ANNULÉ (motif + auteur), son reçu reste numéroté ;
* numérotation continue par série et par année (``FAC-``, ``AV-``, ``REC-``) via
  ``core.references.next_reference`` (verrou PostgreSQL).
"""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import models
from django.db.models import Q

from core.models import UUIDModel


class _NoDeleteQuerySet(models.QuerySet):
    def delete(self):
        raise PermissionDenied("Les pièces comptables ne se suppriment pas.")


class Invoice(UUIDModel):
    class Kind(models.TextChoices):
        INVOICE = "INVOICE", "Facture"
        CREDIT_NOTE = "CREDIT_NOTE", "Avoir"

    class Status(models.TextChoices):
        ISSUED = "ISSUED", "Émise"
        PARTIALLY_PAID = "PARTIALLY_PAID", "Partiellement payée"
        PAID = "PAID", "Payée"
        CANCELLED = "CANCELLED", "Annulée par avoir"

    MUTABLE_FIELDS = frozenset({"status", "amount_paid", "sent_at"})

    reference = models.CharField(max_length=30, unique=True)
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.INVOICE)
    client = models.ForeignKey("crm.Client", on_delete=models.PROTECT, related_name="invoices")
    quote = models.ForeignKey(
        "quotes.Quote", on_delete=models.PROTECT, null=True, blank=True, related_name="invoices"
    )
    original_invoice = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="credit_notes"
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ISSUED)
    issue_date = models.DateField()
    due_date = models.DateField()
    currency = models.CharField(max_length=4, default="FCFA")
    total_ht = models.DecimalField(max_digits=14, decimal_places=2)
    tva_rate = models.DecimalField(max_digits=5, decimal_places=2)
    total_tva = models.DecimalField(max_digits=14, decimal_places=2)
    total_ttc = models.DecimalField(max_digits=14, decimal_places=2)
    amount_paid = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    billing_snapshot = models.JSONField()  # coordonnées du client figées à l'émission
    seller_snapshot = models.JSONField()  # coordonnées de GTV figées à l'émission
    notes = models.TextField(blank=True, null=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="issued_invoices"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)  # dernier envoi au client

    objects = _NoDeleteQuerySet.as_manager()

    class Meta:
        ordering = ["-issue_date", "-reference"]
        constraints = [
            models.CheckConstraint(
                condition=Q(kind="INVOICE", original_invoice__isnull=True, total_ttc__gte=0)
                | Q(kind="CREDIT_NOTE", original_invoice__isnull=False, total_ttc__lte=0),
                name="chk_invoice_kind_consistency",
            ),
            models.CheckConstraint(
                condition=Q(due_date__gte=models.F("issue_date")), name="chk_invoice_due_date"
            ),
            models.CheckConstraint(condition=Q(amount_paid__gte=0), name="chk_invoice_amount_paid"),
        ]
        indexes = [
            models.Index(fields=["client", "-issue_date"], name="invoice_client_idx"),
            models.Index(fields=["status", "due_date"], name="invoice_status_due_idx"),
        ]

    def __str__(self) -> str:
        return self.reference

    @property
    def balance_due(self):
        """Reste à payer : nul pour un avoir et pour une facture annulée par avoir ; tient compte
        des éventuels avoirs partiels émis sur la facture."""
        if self.kind != self.Kind.INVOICE or self.status == self.Status.CANCELLED:
            return Decimal(0)
        credited = sum((-c.total_ttc for c in self.credit_notes.all()), Decimal(0))
        return max(Decimal(0), self.total_ttc - credited - self.amount_paid)

    def save(self, *args, **kwargs):
        if not self._state.adding:
            fields = kwargs.get("update_fields")
            if fields is None or not set(fields) <= self.MUTABLE_FIELDS:
                raise PermissionDenied("Une facture émise ne se modifie pas : émettre un avoir.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionDenied("Une facture ne se supprime pas : émettre un avoir.")


class InvoiceLine(UUIDModel):
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="lines")
    label = models.CharField(max_length=255)
    quantity = models.PositiveIntegerField()
    unit_price_ht = models.DecimalField(max_digits=12, decimal_places=2)
    discount_pct = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    total_ht = models.DecimalField(max_digits=14, decimal_places=2)  # négatif sur un avoir
    sort_order = models.IntegerField(default=0)

    objects = _NoDeleteQuerySet.as_manager()

    class Meta:
        ordering = ["sort_order"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="chk_invoice_line_quantity"),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise PermissionDenied("Une ligne de facture ne se modifie pas.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionDenied("Une ligne de facture ne se supprime pas.")


class Payment(UUIDModel):
    """Encaissement d'une facture ; chaque paiement porte son numéro de reçu (``REC-``)."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "En attente de validation"
        CONFIRMED = "CONFIRMED", "Validé"
        CANCELLED = "CANCELLED", "Annulé"

    class Method(models.TextChoices):
        TRANSFER = "TRANSFER", "Virement bancaire"
        CHEQUE = "CHEQUE", "Chèque"
        CASH = "CASH", "Espèces"
        AIRTEL_MONEY = "AIRTEL_MONEY", "Airtel Money"
        MOOV_MONEY = "MOOV_MONEY", "Moov Money"
        CARD = "CARD", "Carte bancaire (TPE)"

    MUTABLE_FIELDS = frozenset(
        {
            "status",
            "validated_at",
            "validated_by",
            "cancelled_at",
            "cancelled_by",
            "cancel_reason",
        }
    )

    reference = models.CharField(max_length=30, unique=True)  # numéro de reçu
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="payments")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.CONFIRMED)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    paid_on = models.DateField()
    method = models.CharField(max_length=20, choices=Method.choices)
    transaction_ref = models.CharField(max_length=100, blank=True, null=True)
    notes = models.CharField(max_length=500, blank=True, null=True)
    received_by = models.ForeignKey(  # vide : paiement déclaré par le client dans son espace
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="received_payments",
    )
    validated_at = models.DateTimeField(null=True, blank=True)
    validated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="validated_payments",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="cancelled_payments",
    )
    cancel_reason = models.CharField(max_length=500, blank=True, null=True)

    objects = _NoDeleteQuerySet.as_manager()

    class Meta:
        ordering = ["-paid_on", "-reference"]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="chk_payment_amount_positive"),
        ]
        indexes = [models.Index(fields=["paid_on"], name="payment_paid_on_idx")]

    def __str__(self) -> str:
        return self.reference

    @property
    def received_by_label(self) -> str:
        return self.received_by.name if self.received_by_id else "Client (espace client)"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            fields = kwargs.get("update_fields")
            if fields is None or not set(fields) <= self.MUTABLE_FIELDS:
                raise PermissionDenied("Un paiement enregistré ne se modifie pas : l'annuler.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionDenied("Un paiement ne se supprime pas : l'annuler.")
