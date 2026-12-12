"""Charge les formats publicitaires usuels des télévisions publiques d'Afrique centrale.

    python manage.py load_formats

Idempotent : un format déjà présent (même code, ou même libellé) n'est ni recréé ni modifié.
Liste à confirmer avec Gabon 1ère ; les tarifs se saisissent ensuite dans une grille.
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from catalog.models import Format

C = Format.Category

# (code, libellé, catégorie, durée en secondes ou None si variable / sans objet)
STANDARD_FORMATS = [
    # Les spots
    ("SPOT_15S", "Spot 15s", C.SPOT, 15),
    ("SPOT_30S", "Spot 30s", C.SPOT, 30),
    ("SPOT_45S", "Spot 45s", C.SPOT, 45),
    ("SPOT_60S", "Spot 60s", C.SPOT, 60),
    ("SPOT_JT", "Spot avant ou après le journal télévisé", C.SPOT, None),
    ("SPOT_SERIES", "Spot dans les séries et feuilletons", C.SPOT, None),
    # Le parrainage
    ("PARRAIN_EMISSION", "Parrainage d'émission (billboard)", C.PARRAINAGE, None),
    ("PARRAIN_JT", "Parrainage du journal télévisé", C.PARRAINAGE, None),
    ("PARRAIN_METEO", "Parrainage de la météo", C.PARRAINAGE, None),
    ("PARRAIN_SPORT", "Parrainage d'événements sportifs", C.PARRAINAGE, None),
    # Les formats longs
    ("PUBLIREPORTAGE", "Publireportage", C.AUTRE, None),
    ("MICRO_PROGRAMME", "Micro-programme (1 à 2 min 30)", C.AUTRE, None),
    ("PAGE_MAGAZINE", "Page magazine (3 ou 7 min)", C.AUTRE, None),
    ("PLACEMENT_PRODUIT", "Placement de produit dans une émission", C.HABILLAGE, None),
    ("PRESENTATION_PLATEAU", "Présentation de produit en plateau", C.AUTRE, None),
    # L'information
    ("INVITE_JT", "Invité au journal télévisé", C.AUTRE, None),
    ("SUJET_JT", "Sujet commandé pour le JT", C.AUTRE, None),
    ("COUVERTURE_EVENEMENT", "Couverture d'un événement (reportage)", C.AUTRE, None),
    # Les annonces
    ("COMMUNIQUE", "Communiqué ou avis lu à l'antenne", C.AUTRE, None),
    ("COMMUNIQUE_NECRO", "Communiqué nécrologique", C.AUTRE, None),
]


class Command(BaseCommand):
    help = "Ajoute les 20 formats publicitaires usuels (sans toucher aux formats existants)."

    @transaction.atomic
    def handle(self, *args, **options):
        codes = set(Format.objects.values_list("code", flat=True))
        labels = {label.casefold() for label in Format.objects.values_list("label", flat=True)}
        created, skipped = [], []
        for code, label, category, duration in STANDARD_FORMATS:
            if code in codes or label.casefold() in labels:
                skipped.append(label)
                continue
            Format.objects.create(code=code, label=label, category=category, duration_sec=duration)
            created.append(label)
        for label in created:
            self.stdout.write(f"  + {label}")
        if skipped:
            self.stdout.write(f"Déjà présents, laissés tels quels : {', '.join(skipped)}")
        self.stdout.write(self.style.SUCCESS(f"{len(created)} format(s) ajouté(s)."))
