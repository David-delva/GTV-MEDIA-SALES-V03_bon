"""F7 — valeurs initiales de ``setting`` (SQL 003).

⏳ FICHIER EN ATTENTE : le préfixe ``_`` le fait ignorer par Django.
À activer en G1, une fois ``makemigrations core`` exécuté :
    git mv core/migrations/_0002_seed_settings.py core/migrations/0002_seed_settings.py
puis vérifier que ``dependencies`` pointe bien vers la migration initiale générée.
"""

from django.db import migrations

INITIAL_SETTINGS = [
    ("tva_rate", 0, "Taux de TVA (%) — [À REMPLIR PAR GTV]"),
    ("currency", "XAF", "Devise"),
    ("basket_ttl_anon", 7, "Durée de vie panier anonyme (jours)"),
    ("basket_ttl_auth", 30, "Durée de vie panier prospect (jours)"),
    ("forbidden_sectors", [], "Secteurs interdits (liste paramétrable)"),
    ("demo_mode", True, "Mode démonstration actif"),
]


def seed_settings(apps, schema_editor):
    Setting = apps.get_model("core", "Setting")
    for key, value, label in INITIAL_SETTINGS:
        # get_or_create : ne jamais écraser une valeur déjà modifiée par GTV
        Setting.objects.get_or_create(key=key, defaults={"value": value, "label": label})


def unseed_settings(apps, schema_editor):
    Setting = apps.get_model("core", "Setting")
    Setting.objects.filter(key__in=[k for k, _, _ in INITIAL_SETTINGS]).delete()


class Migration(migrations.Migration):
    dependencies = [("core", "0001_initial")]
    operations = [migrations.RunPython(seed_settings, unseed_settings)]
