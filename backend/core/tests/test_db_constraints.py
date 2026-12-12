# backend/core/tests/test_db_constraints.py
"""Contraintes de base de données (tâche N8) : ce sont les garde-fous de dernier recours, qui
tiennent même si une vue, un script ou un shell contourne la validation applicative.

Chaque test vérifie que la bonne contrainte se déclenche (le nom apparaît dans l'erreur
PostgreSQL), pas seulement qu'« une » erreur survient. Les écritures fautives sont isolées dans
un ``transaction.atomic()`` pour que la transaction du test reste utilisable.
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from django.db import IntegrityError, connection, transaction

from accounts.models import Role, User
from audience.models import AudienceDataset
from core.tests.factories import (
    create_audience,
    create_client,
    create_format,
    create_line,
    create_project,
    create_rate_card,
    create_user,
)
from crm.models import Advertiser, Contact
from pricing.models import Coefficient, RateCard
from projects.models import Project
from quotes.models import Appointment
from scoring.models import ScoringWeightSet

pytestmark = pytest.mark.django_db


def violates(constraint: str):
    """Attend un ``IntegrityError`` nommant la contrainte ``constraint``."""
    return pytest.raises(IntegrityError, match=constraint)


@pytest.fixture
def admin():
    return create_user(Role.ADMIN)


def test_la_base_de_test_est_postgresql():
    assert connection.vendor == "postgresql"


# ── grille tarifaire : une seule grille par défaut ───────────────────────────
class TestRateCardConstraints:
    def test_une_seule_grille_par_defaut(self, admin):
        create_rate_card(admin, status="ACTIVE", is_default=True)
        with violates("uq_rate_card_single_default"), transaction.atomic():
            create_rate_card(admin, status="ACTIVE", is_default=True)

    def test_plusieurs_grilles_non_par_defaut_sont_permises(self, admin):
        create_rate_card(admin, status="ACTIVE", is_default=True)
        create_rate_card(admin, status="ACTIVE", is_default=False)
        create_rate_card(admin, status="DRAFT", is_default=False)
        create_rate_card(admin, status="ARCHIVED", is_default=False)
        assert RateCard.objects.filter(is_default=True).count() == 1

    def test_la_grille_par_defaut_doit_etre_active(self, admin):
        for status in ("DRAFT", "ARCHIVED"):
            with violates("chk_rate_card_default_active"), transaction.atomic():
                create_rate_card(admin, status=status, is_default=True)

    def test_la_fin_de_validite_doit_suivre_le_debut(self, admin):
        with violates("chk_rate_card_validity"), transaction.atomic():
            create_rate_card(admin, valid_from=date(2026, 6, 1), valid_to=date(2026, 6, 1))
        with violates("chk_rate_card_validity"), transaction.atomic():
            create_rate_card(admin, valid_from=date(2026, 6, 1), valid_to=date(2026, 5, 31))

    def test_validite_valide_ou_ouverte(self, admin):
        create_rate_card(
            admin, is_default=False, valid_from=date(2026, 6, 1), valid_to=date(2026, 6, 2)
        )
        create_rate_card(admin, is_default=False, valid_from=date(2026, 6, 1), valid_to=None)


# ── lignes tarifaires ────────────────────────────────────────────────────────
class TestRateCardLineConstraints:
    @pytest.fixture
    def card(self, admin):
        return create_rate_card(admin, status="DRAFT", is_default=False)

    def test_prix_brut_positif_ou_nul(self, card):
        fmt = create_format()
        create_line(card, fmt, gross_price="0")
        with violates("chk_rcl_gross_price"), transaction.atomic():
            create_line(card, fmt, daypart="DAY", gross_price="-1")

    @pytest.mark.parametrize("pct", ["-0.01", "100.01"])
    def test_remise_max_entre_0_et_100(self, card, pct):
        with violates("chk_rcl_discount_max_pct"), transaction.atomic():
            create_line(card, create_format(), discount_max_pct=pct)

    @pytest.mark.parametrize("pct", ["0", "100"])
    def test_bornes_de_remise_acceptees(self, card, pct):
        create_line(card, create_format(), discount_max_pct=pct)

    def test_unicite_ligne_sans_support(self, card):
        """(grille, format, support, tranche, canal, durée) unique même avec support/durée NULL."""
        fmt = create_format()
        create_line(card, fmt, "PRIME", "GTV1")
        with violates("uq_rate_card_line"), transaction.atomic():
            create_line(card, fmt, "PRIME", "GTV1")

    def test_durees_differentes_sans_support_et_canaux_avec_support_permis(self, card):
        from catalog.models import Support

        fmt = create_format()
        create_line(card, fmt, "PRIME", "GTV1", duration_s=15)
        create_line(card, fmt, "PRIME", "GTV1", duration_s=30)
        sup = Support.objects.create(code="TV_SUP", label="TV", type="tv")
        create_line(card, fmt, "PRIME", "GTV1", support=sup, duration_s=30)
        create_line(card, fmt, "PRIME", "GTV2", support=sup, duration_s=30)
        with violates("uq_rate_card_line"), transaction.atomic():
            create_line(card, fmt, "PRIME", "GTV1", support=sup, duration_s=30)

    def test_meme_format_autre_tranche_ou_canal_permis(self, card):
        fmt = create_format()
        create_line(card, fmt, "PRIME", "GTV1")
        create_line(card, fmt, "DAY", "GTV1")
        create_line(card, fmt, "PRIME", "GTV2")

    def test_taux_de_remise_conditionnel_borne(self, card):
        from pricing.models import DiscountRule

        create_line(card, create_format())
        with violates("chk_discount_rule_rate_pct"), transaction.atomic():
            DiscountRule.objects.create(
                rate_card=card, type="volume", threshold_qty=5, rate_pct=Decimal("100.5")
            )

    def test_coefficient_unique_par_grille_type_cle_et_date(self, card):
        kwargs = dict(rate_card=card, type="daypart", key="PRIME", value=Decimal("1.500"))
        Coefficient.objects.create(valid_from=date(2026, 1, 1), **kwargs)
        Coefficient.objects.create(valid_from=date(2026, 7, 1), **kwargs)  # autre date : permis
        with violates("uq_coefficient"), transaction.atomic():
            Coefficient.objects.create(valid_from=date(2026, 1, 1), **kwargs)


# ── jeu de pondérations : un seul actif ──────────────────────────────────────
class TestScoringWeightSetConstraints:
    @staticmethod
    def make(admin, is_active):
        return ScoringWeightSet.objects.create(
            version_label=f"V-{uuid.uuid4().hex[:6]}",
            weights={"C1": 1},
            objective_matrix={},
            repetition_targets={},
            is_active=is_active,
            created_by=admin,
        )

    def test_une_seule_version_active(self, admin):
        self.make(admin, True)
        with violates("uq_scoring_weight_active"), transaction.atomic():
            self.make(admin, True)

    def test_plusieurs_versions_inactives_permises(self, admin):
        self.make(admin, True)
        self.make(admin, False)
        self.make(admin, False)
        assert ScoringWeightSet.objects.filter(is_active=True).count() == 1

    def test_activer_une_autre_version_apres_desactivation(self, admin):
        first = self.make(admin, True)
        first.is_active = False
        first.save()
        self.make(admin, True)
        assert ScoringWeightSet.objects.filter(is_active=True).count() == 1


# ── e-mail unique, insensible à la casse ─────────────────────────────────────
class TestUserEmailConstraint:
    def test_email_unique_sans_tenir_compte_de_la_casse(self):
        """``bulk_create`` contourne ``User.save()`` (qui normalise en minuscules) : seule la
        contrainte ``Lower(email)`` de la base peut alors refuser le doublon."""
        User.objects.bulk_create([User(email="Jean@gtv.ga", name="Jean", role=Role.DG)])
        with violates("uq_user_email_ci"), transaction.atomic():
            User.objects.bulk_create([User(email="jean@GTV.ga", name="Jean 2", role=Role.DG)])

    def test_le_doublon_exact_est_aussi_refuse(self):
        User.objects.bulk_create([User(email="a@gtv.ga", name="A", role=Role.DG)])
        with pytest.raises(IntegrityError), transaction.atomic():
            User.objects.bulk_create([User(email="a@gtv.ga", name="A bis", role=Role.DG)])

    def test_emails_differents_permis(self):
        User.objects.bulk_create(
            [
                User(email="a@gtv.ga", name="A", role=Role.DG),
                User(email="b@gtv.ga", name="B", role=Role.DG),
            ]
        )
        assert User.objects.count() == 2

    def test_la_creation_normalisee_par_le_manager_refuse_le_doublon_de_casse(self):
        create_user(email="Marie@gtv.ga")
        with pytest.raises(IntegrityError), transaction.atomic():
            create_user(email="marie@GTV.ga")


# ── CHECK de dates et de bornes ──────────────────────────────────────────────
class TestDateChecks:
    @pytest.fixture
    def ctx(self, admin):
        return {"owner": admin, "card": create_rate_card(admin), "client": create_client()}

    def project(self, ctx, **extra):
        return create_project(ctx["owner"], ctx["card"], client=ctx["client"], **extra)

    def test_projet_fin_de_campagne_apres_ou_egale_au_debut(self, ctx):
        self.project(
            ctx, campaign_start=date(2026, 12, 1), campaign_end=date(2026, 12, 1)
        )  # égalité permise
        self.project(ctx, campaign_start=date(2026, 12, 1), campaign_end=date(2026, 12, 31))
        with violates("chk_project_campaign_dates"), transaction.atomic():
            self.project(ctx, campaign_start=date(2026, 12, 2), campaign_end=date(2026, 12, 1))

    def test_projet_dates_partielles_ou_absentes_permises(self, ctx):
        self.project(ctx)
        self.project(ctx, campaign_start=date(2026, 12, 1))
        self.project(ctx, campaign_end=date(2026, 12, 1))
        assert Project.objects.count() == 3

    def test_audience_periode_fin_strictement_apres_debut(self):
        fmt = create_format()
        base = dict(
            format=fmt, daypart="PRIME", channel="GTV1", target_segment="F", source="DEMO_FICTIF"
        )
        AudienceDataset.objects.create(
            period_start=date(2026, 1, 1), period_end=date(2026, 1, 2), **base
        )
        for end in (date(2026, 1, 1), date(2025, 12, 31)):  # égalité refusée
            with violates("chk_audience_period"), transaction.atomic():
                AudienceDataset.objects.create(
                    period_start=date(2026, 1, 1), period_end=end, **base
                )

    @pytest.mark.parametrize("reach", ["-0.1", "100.1", "250"])
    def test_audience_couverture_entre_0_et_100(self, reach):
        with violates("chk_audience_reach"), transaction.atomic():
            create_audience(create_format(), reach_pct=reach)

    @pytest.mark.parametrize("reach", ["0", "100", "35.5", None])
    def test_audience_couverture_bornes_et_null_acceptes(self, reach):
        dataset = create_audience(create_format(), reach_pct=reach)
        assert dataset.pk

    def test_rendez_vous_fin_strictement_apres_debut(self):
        advertiser = Advertiser.objects.create(company_name="ACME")
        contact = Contact.objects.create(
            advertiser=advertiser, full_name="Jeanne", email="j@acme.ga"
        )
        start = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
        Appointment.objects.create(
            contact=contact,
            type=Appointment.Type.values[0],
            slot_start=start,
            slot_end=start + timedelta(hours=1),
        )
        for end in (start, start - timedelta(minutes=1)):
            with violates("chk_appointment_slot"), transaction.atomic():
                Appointment.objects.create(
                    contact=contact, type=Appointment.Type.values[0], slot_start=start, slot_end=end
                )

    def test_ics_uid_unique_mais_plusieurs_null_permis(self):
        advertiser = Advertiser.objects.create(company_name="ACME")
        contact = Contact.objects.create(
            advertiser=advertiser, full_name="Jeanne", email="j@acme.ga"
        )
        start = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
        make = lambda uid: Appointment.objects.create(  # noqa: E731
            contact=contact, type=Appointment.Type.values[0], slot_start=start,
            slot_end=start + timedelta(hours=1), ics_uid=uid,
        )  # fmt: skip
        make(None), make(None), make("uid-1")
        with pytest.raises(IntegrityError), transaction.atomic():
            make("uid-1")


def test_les_contraintes_declarees_existent_toutes_en_base(admin):
    """Garde-fou : une contrainte déclarée dans ``Meta`` mais absente d'une migration passerait
    inaperçue. Ici on lit ``pg_constraint`` et on compare au code des modèles."""
    from django.apps import apps

    declared = {
        constraint.name
        for model in apps.get_models()
        if model._meta.app_label
        in {"accounts", "pricing", "audience", "projects", "quotes", "scoring", "crm"}
        for constraint in model._meta.constraints
    }
    with connection.cursor() as cursor:
        cursor.execute("SELECT conname FROM pg_constraint UNION SELECT indexname FROM pg_indexes")
        existing = {row[0] for row in cursor.fetchall()}
    assert not (declared - existing), (
        f"Contraintes manquantes en base : {sorted(declared - existing)}"
    )


def test_client_nom_unique_insensible_a_la_casse_en_base():
    from crm.models import Client

    Client.objects.bulk_create([Client(name="Gabon Telecom")])
    with violates("uq_client_name_ci"), transaction.atomic():
        Client.objects.bulk_create([Client(name="gabon telecom")])
