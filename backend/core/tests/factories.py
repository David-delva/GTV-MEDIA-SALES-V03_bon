# backend/core/tests/factories.py
"""Fabriques de données de test (fonctions simples, sans dépendance à factory_boy)."""

import itertools
from datetime import date, timedelta
from decimal import Decimal

from rest_framework.test import APIClient

from accounts.models import Role, User
from audience.models import AudienceDataset
from catalog.models import Format
from crm.models import Client
from pricing.models import RateCard, RateCardLine
from projects.models import Project

PASSWORD = "Str0ng-Passw0rd!"
_seq = itertools.count(1)


def create_user(role=Role.COMMERCIAL, email=None, **extra) -> User:
    n = next(_seq)
    return User.objects.create_user(
        email=email or f"user{n}@gtv.ga",
        password=PASSWORD,
        name=extra.pop("name", f"Utilisateur {n}"),
        role=role,
        **extra,
    )


def client_for(user: User | None = None) -> APIClient:
    """Client API ; avec ``user``, une session Django est ouverte (CSRF non exigé, comme en test)."""
    client = APIClient()
    if user is not None:
        client.force_login(user)
    return client


def create_format(code=None, category="SPOT", duration_sec=30, **extra) -> Format:
    n = next(_seq)
    return Format.objects.create(
        code=code or f"FMT_{n}",
        label=extra.pop("label", f"Format {n}"),
        category=category,
        duration_sec=duration_sec,
        **extra,
    )


def create_rate_card(created_by, status="ACTIVE", is_default=None, name=None, **extra) -> RateCard:
    if is_default is None:
        is_default = status == "ACTIVE"
    return RateCard.objects.create(
        name=name or f"Grille {next(_seq)}",
        valid_from=extra.pop("valid_from", date(2026, 1, 1)),
        status=status,
        is_default=is_default,
        created_by=created_by,
        **extra,
    )


def create_line(
    rate_card,
    format,
    daypart="PRIME",
    channel="GTV1",
    gross_price="500000",
    discount_max_pct="15",
    is_negotiable=True,
    **extra,
) -> RateCardLine:
    return RateCardLine.objects.create(
        rate_card=rate_card,
        format=format,
        daypart=daypart,
        channel=channel,
        gross_price=Decimal(gross_price),
        discount_max_pct=Decimal(discount_max_pct),
        is_negotiable=is_negotiable,
        **extra,
    )


def create_audience(
    format,
    daypart="PRIME",
    channel="GTV1",
    segment="FEMMES_25_49",
    period_end=date(2026, 3, 31),
    grp="12.5",
    reach_pct="35",
    affinity_index="125",
    **extra,
) -> AudienceDataset:
    return AudienceDataset.objects.create(
        format=format,
        daypart=daypart,
        channel=channel,
        target_segment=segment,
        period_start=period_end - timedelta(days=89),
        period_end=period_end,
        source="DEMO_FICTIF",
        grp=None if grp is None else Decimal(grp),
        reach_pct=None if reach_pct is None else Decimal(reach_pct),
        affinity_index=None if affinity_index is None else Decimal(affinity_index),
        **extra,
    )


def create_client(name=None, is_active=True, **extra) -> Client:
    return Client.objects.create(name=name or f"Client {next(_seq)}", is_active=is_active, **extra)


def create_project(
    owner, rate_card, client=None, reference=None, status="DRAFT", **extra
) -> Project:
    n = next(_seq)
    return Project.objects.create(
        reference=reference or f"PRJ-2026-{n:04d}",
        title=extra.pop("title", f"Projet {n}"),
        client=client or create_client(),
        owner=owner,
        rate_card=rate_card,
        status=status,
        **extra,
    )


def setup_catalog(admin):
    """Une grille ACTIVE par défaut avec 2 lignes et une audience : base de la plupart des tests."""
    fmt_a = create_format("SPOT_30S", label="Spot 30 s")
    fmt_b = create_format(
        "PARRAIN_JT", category="PARRAINAGE", duration_sec=None, label="Parrainage JT"
    )
    card = create_rate_card(admin, name="Grille 2026")
    line_a = create_line(card, fmt_a, "PRIME", "GTV1", "500000", "15", True)
    line_b = create_line(card, fmt_b, "DAY", "GTV1", "300000", "5", False)
    create_audience(fmt_a, "PRIME", "GTV1", "FEMMES_25_49")
    return {"card": card, "fmt_a": fmt_a, "fmt_b": fmt_b, "line_a": line_a, "line_b": line_b}
