# backend/core/management/commands/seed_demo.py
"""Jeu de données de DÉMONSTRATION (tâche G8) : rend l'application utilisable dès l'installation.

    python manage.py seed_demo                 # référentiels + grille active + audiences + clients
    python manage.py seed_demo --with-users    # + comptes admin / commercial / lecteur de démo

Idempotente : relancée, elle complète ce qui manque sans dupliquer ni écraser une donnée déjà
modifiée. Toutes les valeurs (tarifs, audiences, clients) sont FICTIVES (source ``DEMO_FICTIF``).

Comptes de démo : mot de passe lu dans ``SEED_PASSWORD`` (sinon une valeur de développement
est utilisée et affichée). Refusé hors DEBUG sauf ``--force`` : jamais de comptes connus en
production.
"""

import os
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import Role, User
from audience.models import AudienceDataset
from catalog.models import Format
from crm.models import Client
from pricing.models import RateCard, RateCardLine
from scoring.engine.scoring_engine import DEFAULT_WEIGHTS
from scoring.models import ScoringWeightSet

DEV_PASSWORD = "GtvDemo-2026!"

DEMO_USERS = [
    ("admin@gtv.ga", "Administrateur GTV", Role.ADMIN),
    ("commercial@gtv.ga", "Commercial GTV", Role.COMMERCIAL),
    ("lecteur@gtv.ga", "Lecteur GTV", Role.VIEWER),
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

# tarif brut de base d'un spot 30 s (XAF) par tranche ; les autres formats en dérivent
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

CLIENTS = [
    ("Banque Équatoriale du Gabon (démo)", "BANQUE"),
    ("Okoumé Télécom (démo)", "TELECOM"),
    ("Brasseries de l'Estuaire (démo)", "BOISSONS"),
    ("Supermarchés Nyanga (démo)", "DISTRIBUTION"),
    ("Assurances Ogooué (démo)", "ASSURANCE"),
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

    def handle(self, *args, **options):
        if options["with_users"] and not settings.DEBUG and not options["force"]:
            raise CommandError(
                "Comptes de démo refusés hors DEBUG (mots de passe connus). Ajoutez --force si "
                "vous savez ce que vous faites."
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

        self.stdout.write(self.style.SUCCESS("Données de démonstration prêtes."))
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
                        gross_price=(price / 1000).quantize(Decimal(1)) * 1000,  # arrondi au millier
                        discount_max_pct=Decimal(DISCOUNT_MAX[daypart]),
                        currency="XAF",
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
        for name, sector in CLIENTS:
            Client.objects.get_or_create(name=name, defaults={"sector": sector})
