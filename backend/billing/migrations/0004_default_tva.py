"""TVA gabonaise au taux normal (18 %) tant qu'aucun taux n'a été saisi.

Seule la valeur initiale (0) est remplacée ; les devis et factures existants gardent leur taux
figé. Le taux se change dans Administration > Facturation.
"""

from django.db import migrations


def set_default(apps, schema_editor):
    Setting = apps.get_model("core", "Setting")
    row = Setting.objects.filter(pk="tva_rate").first()
    if row is not None and row.value in (0, "0"):
        row.value = 18
        row.label = "Taux de TVA (%)"
        row.save()


class Migration(migrations.Migration):
    dependencies = [("billing", "0003_invoice_sent_at"), ("core", "0002_seed_settings")]
    operations = [migrations.RunPython(set_default, migrations.RunPython.noop)]
