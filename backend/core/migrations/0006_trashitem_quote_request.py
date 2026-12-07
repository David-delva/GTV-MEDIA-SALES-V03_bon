from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0005_ecrans_publicitaires")]

    operations = [
        migrations.AlterField(
            model_name="trashitem",
            name="kind",
            field=models.CharField(
                choices=[
                    ("rate_card_line", "Assistant de campagne / ligne tarifaire"),
                    ("quote", "Devis"),
                    ("follow_up", "Relance"),
                    ("quote_line", "Ligne de devis"),
                    ("ad_break", "Écran publicitaire"),
                    ("quote_request", "Demande de devis"),
                ],
                max_length=30,
            ),
        ),
    ]
