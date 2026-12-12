"""Commande ``load_formats`` : formats usuels ajoutés une seule fois, existants préservés."""

import pytest
from django.core.management import call_command

from catalog.management.commands.load_formats import STANDARD_FORMATS
from catalog.models import Format

pytestmark = pytest.mark.django_db


def test_ajoute_les_formats_usuels_une_seule_fois():
    Format.objects.create(code="MON_SPOT", label="spot 15S", category="SPOT")  # même libellé
    call_command("load_formats")
    call_command("load_formats")
    assert Format.objects.count() == len(STANDARD_FORMATS)
    assert not Format.objects.filter(code="SPOT_15S").exists()
    assert Format.objects.get(code="SPOT_30S").duration_sec == 30
    assert Format.objects.get(code="PARRAIN_METEO").category == "PARRAINAGE"
