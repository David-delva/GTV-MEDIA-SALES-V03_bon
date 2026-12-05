"""Paramètres de facturation (R3) : modifiables par un ADMIN (onglet « Facturation »).

``get_or_create`` : une valeur déjà réglée par GTV n'est jamais écrasée.
"""

from django.db import migrations

BILLING_SETTINGS = [
    ("payment_terms_days", 30, "Délai de paiement des factures (jours)"),
    ("quote_validity_days", 30, "Durée de validité d'un devis (jours)"),
    (
        "company_info",
        {
            "name": "Gabon Télévisions — GTV Media Sales",
            "address": "[À REMPLIR PAR GTV]",
            "city": "Libreville",
            "country": "Gabon",
            "tax_id": "",
            "rccm": "",
            "phone": "",
            "email": "",
            "bank_details": "",
        },
        "Coordonnées de GTV imprimées sur les devis, factures et reçus",
    ),
    (
        "quote_conditions",
        "Diffusion sous réserve de disponibilité des écrans à la date de commande. "
        "Le matériel de diffusion est fourni par l'annonceur au plus tard 72 heures avant "
        "la première diffusion.",
        "Conditions par défaut imprimées sur les devis",
    ),
    (
        "invoice_footer",
        "En cas de retard de paiement, des pénalités pourront être appliquées. "
        "[Mentions légales À VALIDER PAR LE COMPTABLE DE GTV]",
        "Mentions imprimées en pied de facture",
    ),
]


def seed(apps, schema_editor):
    Setting = apps.get_model("core", "Setting")
    for key, value, label in BILLING_SETTINGS:
        Setting.objects.get_or_create(key=key, defaults={"value": value, "label": label})


def unseed(apps, schema_editor):
    Setting = apps.get_model("core", "Setting")
    Setting.objects.filter(key__in=[k for k, _, _ in BILLING_SETTINGS]).delete()


class Migration(migrations.Migration):
    dependencies = [("billing", "0001_initial"), ("core", "0002_seed_settings")]
    operations = [migrations.RunPython(seed, unseed)]
