"""Les montants déjà enregistrés en « XAF » passent à « FCFA » (même monnaie, nouveau libellé)."""

from django.db import migrations


def forwards(apps, schema_editor):
    for app, model in (("pricing", "RateCardLine"), ("quotes", "Quote"), ("billing", "Invoice")):
        apps.get_model(app, model).objects.filter(currency="XAF").update(currency="FCFA")
    apps.get_model("core", "Setting").objects.filter(key="currency", value="XAF").update(value="FCFA")
    QuoteRequest = apps.get_model("quotes", "QuoteRequest")
    for request in QuoteRequest.objects.filter(plan_snapshot__isnull=False).iterator():
        changed = False
        rows = request.plan_snapshot if isinstance(request.plan_snapshot, list) else []
        for row in rows:
            if isinstance(row, dict) and row.get("currency") == "XAF":
                row["currency"], changed = "FCFA", True
        if changed:
            request.save(update_fields=["plan_snapshot"])


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0003_trashitem"),
        ("pricing", "0002_alter_ratecardline_currency"),
        ("quotes", "0004_alter_quote_currency"),
        ("billing", "0006_alter_invoice_currency"),
    ]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
