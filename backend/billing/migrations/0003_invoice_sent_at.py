from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("billing", "0002_seed_billing_settings")]

    operations = [
        migrations.AddField(
            model_name="invoice",
            name="sent_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
