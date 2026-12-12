# backend/core/management/commands/seed_demo.py
"""Jeu de données de DÉMONSTRATION (tâche G8) : rend l'application utilisable dès l'installation.

    python manage.py seed_demo                 # référentiels + grille active + audiences + clients
    python manage.py seed_demo --with-users    # + comptes admin / commercial / DG de démo
    python manage.py seed_demo --with-sales    # + historique de ventes fictif sur 12 mois
                                               #   (devis, factures, paiements : tableau de bord)

Idempotente : relancée, elle complète ce qui manque sans dupliquer ni écraser une donnée déjà
modifiée. Toutes les valeurs (tarifs, audiences, clients) sont FICTIVES (source ``DEMO_FICTIF``).

L'historique de ventes crée des FACTURES (pièces inaltérables) : refusé hors DEBUG, même avec
``--force``. Il n'est créé qu'une fois (projets « (démo) » déjà présents → ignoré).

Comptes de démo : mot de passe lu dans ``SEED_PASSWORD`` (sinon une valeur de développement
est utilisée et affichée). Refusé hors DEBUG sauf ``--force`` : jamais de comptes connus en
production.
"""

import os
import random
from datetime import datetime, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.test.utils import override_settings
from django.utils import timezone

from accounts.models import Role, User
from audience.models import AudienceDataset
from catalog.models import Format
from core.references import next_reference
from crm.models import Client
from pricing.models import RateCard, RateCardLine
from quotes.models import AdBreak, SlotCapacity
from scoring.engine.scoring_engine import DEFAULT_WEIGHTS
from scoring.models import ScoringWeightSet

DEV_PASSWORD = "GtvDemo-2026!"

DEMO_USERS = [
    ("admin@gtv.ga", "Administrateur GTV", Role.ADMIN),
    ("commercial@gtv.ga", "Commercial GTV", Role.COMMERCIAL),
    ("dg@gtv.ga", "Directeur général GTV", Role.DG),
]

# code, libellé, catégorie, durée (s)
FORMATS = [
    ("SPOT_15S", "Spot 15 secondes", Format.Category.SPOT, 15),
    ("SPOT_30S", "Spot 30 secondes", Format.Category.SPOT, 30),
    ("SPOT_45S", "Spot 45 secondes", Format.Category.SPOT, 45),
    ("PARRAIN_JT", "Parrainage du journal télévisé", Format.Category.PARRAINAGE, None),
    ("PARRAIN_METEO", "Parrainage de la météo", Format.Category.PARRAINAGE, None),
    ("HABILLAGE_ECRAN", "Habillage d'écran", Format.Category.HABILLAGE, None),
]

CHANNELS = ["GABON 1ère", "GABON 24"]

# tarif brut de base d'un spot 30 s (FCFA) par tranche ; les autres formats en dérivent
DAYPART_BASE = {"PRIME": 450_000, "DAY": 220_000, "NUIT": 90_000, "WEEKEND": 300_000}
FORMAT_FACTOR = {
    "SPOT_15S": Decimal("0.60"),
    "SPOT_30S": Decimal("1.00"),
    "SPOT_45S": Decimal("1.40"),
    "PARRAIN_JT": Decimal("2.20"),
    "PARRAIN_METEO": Decimal("1.60"),
    "HABILLAGE_ECRAN": Decimal("1.20"),
}
CHANNEL_FACTOR = {"GABON 1ère": Decimal("1.00"), "GABON 24": Decimal("0.70")}
DISCOUNT_MAX = {"PRIME": 10, "DAY": 15, "NUIT": 25, "WEEKEND": 12}
SPOTS_PER_DAY = {"PRIME": 20, "DAY": 40, "NUIT": 30, "WEEKEND": 25}  # capacités d'exemple
# écrans d'exemple : (tranche, heure, libellé, secondes vendables)
AD_BREAKS = [
    ("DAY", "12:55", "Avant le journal de la mi-journée", 180),
    ("PRIME", "19:55", "Avant le journal du soir", 240),
    ("PRIME", "20:40", "Après la météo", 180),
    ("NUIT", "22:30", "Film du soir", 120),
    ("WEEKEND", "15:00", "Après-midi du week-end", 180),
]

# segment -> (GRP de base, couverture % de base, affinité par tranche)
SEGMENTS = {
    "ENSEMBLE_15_PLUS": (14.0, 38.0, {"PRIME": 100, "DAY": 100, "NUIT": 100, "WEEKEND": 100}),
    "FEMMES_25_49": (11.0, 31.0, {"PRIME": 118, "DAY": 132, "NUIT": 85, "WEEKEND": 110}),
    "HOMMES_25_49": (10.5, 29.0, {"PRIME": 112, "DAY": 78, "NUIT": 120, "WEEKEND": 126}),
    "JEUNES_15_24": (8.0, 24.0, {"PRIME": 95, "DAY": 88, "NUIT": 140, "WEEKEND": 131}),
    "CSP_PLUS": (6.5, 19.0, {"PRIME": 135, "DAY": 70, "NUIT": 92, "WEEKEND": 104}),
}
DAYPART_AUDIENCE = {"PRIME": 1.0, "DAY": 0.55, "NUIT": 0.30, "WEEKEND": 0.75}
CHANNEL_AUDIENCE = {"GABON 1ère": 1.0, "GABON 24": 0.65}

# (nom, secteur, adresse, ville, e-mail de facturation) — adresses e-mail en « .example » (réservé)
CLIENTS = [
    (
        "Banque Équatoriale du Gabon (démo)",
        "BANQUE",
        "Boulevard Triomphal Omar Bongo",
        "Libreville",
        "compta@banque-equatoriale.example",
    ),
    (
        "Okoumé Télécom (démo)",
        "TELECOM",
        "Quartier Louis, immeuble Okoumé",
        "Libreville",
        "factures@okoume-telecom.example",
    ),
    (
        "Brasseries de l'Estuaire (démo)",
        "BOISSONS",
        "Zone industrielle d'Oloumi",
        "Libreville",
        "marketing@brasseries-estuaire.example",
    ),
    (
        "Supermarchés Nyanga (démo)",
        "DISTRIBUTION",
        "Avenue du Grand Village",
        "Port-Gentil",
        "direction@nyanga.example",
    ),
    (
        "Assurances Ogooué (démo)",
        "ASSURANCE",
        "Rue Pecqueur, centre-ville",
        "Libreville",
        "comptabilite@ogooue-assurances.example",
    ),
]
SALES_MARKER = "(démo)"
MONTHS = [
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
]


class Command(BaseCommand):
    help = "Charge un jeu de données de démonstration fictif (idempotent)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--with-users", action="store_true", help="crée aussi les comptes de démonstration"
        )
        parser.add_argument(
            "--force", action="store_true", help="autorise --with-users hors DEBUG (déconseillé)"
        )
        parser.add_argument(
            "--with-sales",
            action="store_true",
            help="crée un historique de ventes fictif (devis, factures, paiements) — DEBUG uniquement",
        )

    def handle(self, *args, **options):
        if options["with_users"] and not settings.DEBUG and not options["force"]:
            raise CommandError(
                "Comptes de démo refusés hors DEBUG (mots de passe connus). Ajoutez --force si "
                "vous savez ce que vous faites."
            )
        if options["with_sales"] and not settings.DEBUG:
            raise CommandError(
                "Historique de ventes fictif refusé hors DEBUG : les factures sont inaltérables."
            )
        with transaction.atomic():
            password = None
            if options["with_users"]:
                password = os.environ.get("SEED_PASSWORD") or DEV_PASSWORD
                self._users(password)
            admin = (
                User.objects.filter(role=Role.ADMIN, is_active=True).order_by("created_at").first()
            )
            if admin is None:
                raise CommandError(
                    "Aucun ADMIN actif : créez-en un (make create-user … --role ADMIN) ou relancez "
                    "avec --with-users."
                )
            formats = self._formats()
            card = self._rate_card(admin, formats)
            self._audiences(formats)
            self._weight_set(admin)
            self._clients()

        sales = 0
        if options["with_sales"]:
            # e-mails de démo capturés en mémoire : ni envoi, ni PDF imprimés dans la console
            with override_settings(
                MAILERS={"default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"}}
            ):
                with transaction.atomic():
                    sales = self._sales(card)

        for channel in CHANNELS:
            for daypart, spots in SPOTS_PER_DAY.items():
                SlotCapacity.objects.get_or_create(
                    channel=channel, daypart=daypart, defaults={"spots_per_day": spots}
                )
            for daypart, air_time, label, seconds in AD_BREAKS:
                AdBreak.objects.get_or_create(
                    channel=channel,
                    daypart=daypart,
                    label=label,
                    defaults={"air_time": air_time, "duration_s": seconds},
                )

        self.stdout.write(self.style.SUCCESS("Données de démonstration prêtes."))
        if options["with_sales"]:
            self.stdout.write(
                f"  Historique de ventes : {sales} projet(s) créé(s)"
                if sales
                else "  Historique de ventes : déjà présent, rien d'ajouté"
            )
        self.stdout.write(f"  Grille par défaut : {card.name} ({card.lines.count()} lignes)")
        if password:
            self.stdout.write("  Comptes (mot de passe identique) :")
            for email, _, role in DEMO_USERS:
                self.stdout.write(f"    {role:<10} {email}")
            shown = "SEED_PASSWORD" if os.environ.get("SEED_PASSWORD") else password
            self.stdout.write(f"  Mot de passe : {shown}")

    # ── étapes ───────────────────────────────────────────────────────────────
    def _users(self, password: str) -> None:
        for email, name, role in DEMO_USERS:
            if not User.objects.filter(email__iexact=email).exists():
                User.objects.create_user(email=email, password=password, name=name, role=role)

    def _formats(self) -> dict[str, Format]:
        result = {}
        for code, label, category, duration in FORMATS:
            fmt, _ = Format.objects.get_or_create(
                code=code, defaults={"label": label, "category": category, "duration_sec": duration}
            )
            result[code] = fmt
        return result

    def _rate_card(self, admin: User, formats: dict[str, Format]) -> RateCard:
        existing = RateCard.objects.filter(is_default=True, status=RateCard.Status.ACTIVE).first()
        if existing is not None:  # ne jamais toucher à une grille déjà publiée
            return existing
        card = RateCard.objects.create(
            name="Grille commerciale 2026 (démo)",
            valid_from=timezone.localdate().replace(month=1, day=1),
            status=RateCard.Status.ACTIVE,
            is_default=True,
            created_by=admin,
        )
        for code, fmt in formats.items():
            for daypart, base in DAYPART_BASE.items():
                for channel in CHANNELS:
                    price = Decimal(base) * FORMAT_FACTOR[code] * CHANNEL_FACTOR[channel]
                    RateCardLine.objects.create(
                        rate_card=card,
                        format=fmt,
                        daypart=daypart,
                        channel=channel,
                        gross_price=(price / 1000).quantize(Decimal(1))
                        * 1000,  # arrondi au millier
                        discount_max_pct=Decimal(DISCOUNT_MAX[daypart]),
                        currency="FCFA",
                        is_negotiable=daypart != "PRIME",
                    )
        return card

    def _audiences(self, formats: dict[str, Format]) -> None:
        if AudienceDataset.objects.filter(source="DEMO_FICTIF").exists():
            return
        period_end = timezone.localdate().replace(day=1) - timedelta(days=1)
        period_start = period_end - timedelta(days=89)
        rows = []
        for fmt in formats.values():
            # les parrainages et habillages sont vus plus longtemps : léger bonus de couverture
            bonus = 1.15 if fmt.category != Format.Category.SPOT else 1.0
            for segment, (grp, reach, affinity) in SEGMENTS.items():
                for daypart, weight in DAYPART_AUDIENCE.items():
                    for channel in CHANNELS:
                        factor = weight * CHANNEL_AUDIENCE[channel] * bonus
                        rows.append(
                            AudienceDataset(
                                format=fmt,
                                daypart=daypart,
                                channel=channel,
                                period_start=period_start,
                                period_end=period_end,
                                source="DEMO_FICTIF",
                                target_segment=segment,
                                grp=Decimal(str(round(grp * factor, 3))),
                                reach_pct=Decimal(str(round(min(reach * factor, 95), 3))),
                                affinity_index=Decimal(affinity[daypart]),
                            )
                        )
        AudienceDataset.objects.bulk_create(rows)

    def _weight_set(self, admin: User) -> None:
        if ScoringWeightSet.objects.filter(is_active=True).exists():
            return
        ScoringWeightSet.objects.create(
            version_label="Pondération par défaut (démo)",
            weights=dict(DEFAULT_WEIGHTS),
            objective_matrix={},
            repetition_targets={},
            is_active=True,
            created_by=admin,
        )

    def _clients(self) -> None:
        for name, sector, address, city, email in CLIENTS:
            client, _ = Client.objects.get_or_create(name=name, defaults={"sector": sector})
            # complète la fiche de facturation sans écraser une valeur déjà saisie
            changed = False
            for field, value in (
                ("legal_name", name.replace(" (démo)", "") + " SA"),
                ("address", address),
                ("city", city),
                ("email", email),
            ):
                if not getattr(client, field):
                    setattr(client, field, value)
                    changed = True
            if changed:
                client.save()

    def _sales(self, card: RateCard) -> int:
        """Historique fictif réaliste, créé par les VRAIS services (mêmes règles que l'interface),
        puis antidaté. Déterministe (graine fixe)."""
        from billing import services as billing
        from billing.models import Invoice, Payment
        from projects.models import Project
        from projects.services import save_simulation
        from quotes import sales
        from quotes.models import Quote

        if Project.objects.filter(title__endswith=SALES_MARKER).exists():
            return 0
        rng = random.Random(2026)
        sellers = list(User.objects.filter(role=Role.COMMERCIAL, is_active=True)) or list(
            User.objects.filter(role=Role.ADMIN, is_active=True)
        )
        clients = list(Client.objects.filter(name__endswith="(démo)").order_by("name"))
        lines = list(card.lines.select_related("format"))
        today = timezone.localdate()
        methods = [
            Payment.Method.TRANSFER,
            Payment.Method.TRANSFER,
            Payment.Method.CHEQUE,
            Payment.Method.AIRTEL_MONEY,
            Payment.Method.MOOV_MONEY,
            Payment.Method.CASH,
        ]
        created = 0
        for index in range(22):
            days_ago = int(350 - index * 15.5) + rng.randint(-4, 4)
            day = today - timedelta(days=max(days_ago, 1))
            seller, client = rng.choice(sellers), rng.choice(clients)
            project = Project.objects.create(
                reference=next_reference(Project, "PRJ"),
                title=f"Campagne {MONTHS[day.month - 1]} {day.year} — {client.name.split(' (')[0]} {SALES_MARKER}",
                client=client,
                owner=seller,
                rate_card=card,
                campaign_start=day + timedelta(days=10),
                campaign_end=day + timedelta(days=40),
                budget_target=None,
            )
            picks = rng.sample(lines, k=rng.randint(2, 4))
            save_simulation(
                project.id,
                {
                    "lines": [
                        {
                            "format_id": ln.format_id,
                            "daypart": ln.daypart,
                            "channel": ln.channel,
                            "quantity": rng.randint(3, 14),
                            "discount_pct": Decimal(rng.choice([0, 0, 5, ln.discount_max_pct])).min(
                                ln.discount_max_pct
                            ),
                            "is_locked": False,
                        }
                        for ln in picks
                    ]
                },
                user=seller,
                request=None,
            )
            project.status = Project.Status.SUBMITTED
            project.save(update_fields=["status", "updated_at"])
            quote = sales.create_quote_from_project(project.id, user=seller, request=None)
            sales.send_quote(quote.id, user=seller, request=None)
            created += 1

            roll = rng.random()
            recent = days_ago < 25
            if recent and roll < 0.6:
                outcome = "PENDING"
            elif roll < 0.3:
                outcome = "REFUSE"
            else:
                outcome = "ACCEPT"
            sent_at = timezone.make_aware(datetime(day.year, day.month, day.day, 10))
            decided_at = sent_at + timedelta(days=rng.randint(2, 9))
            Project.objects.filter(pk=project.pk).update(created_at=sent_at - timedelta(days=3))
            if (
                outcome != "PENDING"
            ):  # décision AVANT d'antidater la validité (sinon : devis expiré)
                reason = (
                    None
                    if outcome == "ACCEPT"
                    else rng.choice(
                        ["Budget reporté", "Tarif trop élevé", "Choix d'un autre média"]
                    )
                )
                locked = Quote.objects.select_for_update().get(pk=quote.pk)
                sales.apply_decision(
                    locked, outcome, reason, via=Quote.DecidedVia.STAFF, user=seller
                )
            Quote.objects.filter(pk=quote.pk).update(
                created_at=sent_at - timedelta(days=1),
                sent_at=sent_at,
                valid_until=day + timedelta(days=30),
                client_decision_at=None if outcome == "PENDING" else decided_at,
            )
            if outcome in ("PENDING", "REFUSE"):
                continue
            invoice = billing.create_invoice_from_quote(quote.id, user=seller, request=None)
            issue = decided_at.date() + timedelta(days=1)
            if issue > today:
                issue = today
            Invoice.objects.filter(pk=invoice.pk).update(
                issue_date=issue, due_date=issue + timedelta(days=30)
            )
            invoice.refresh_from_db()
            age = (today - issue).days
            ttc = invoice.total_ttc
            if age > 75:
                plan = (
                    [ttc]
                    if rng.random() < 0.85
                    else [(ttc * Decimal("0.5")).quantize(Decimal("1"))]
                )
            elif age > 35:
                plan = rng.choice([[ttc], [(ttc * Decimal("0.4")).quantize(Decimal("1"))], []])
            else:
                plan = rng.choice([[], [(ttc * Decimal("0.3")).quantize(Decimal("1"))]])
            for amount in plan:
                method = rng.choice(methods)
                payment = billing.record_payment(
                    invoice.id,
                    {
                        "amount": amount,
                        "paid_on": today,
                        "method": method,
                        "transaction_ref": None
                        if method == Payment.Method.CASH
                        else f"DEMO-{rng.randint(10000, 99999)}",
                    },
                    user=seller,
                    request=None,
                )
                paid_on = min(issue + timedelta(days=rng.randint(8, 50)), today)
                Payment.objects.filter(pk=payment.pk).update(paid_on=paid_on)
        return created
