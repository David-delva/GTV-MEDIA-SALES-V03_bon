from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("crm", "0002_advertiser_client_client_address_client_city_and_more")]

    operations = [
        migrations.AddField(model_name="client", name="access_code_hash",
                            field=models.CharField(blank=True, default="", max_length=200)),
        migrations.AddField(model_name="client", name="access_failed_attempts",
                            field=models.PositiveSmallIntegerField(default=0)),
        migrations.AddField(model_name="client", name="access_locked_until",
                            field=models.DateTimeField(blank=True, null=True)),
    ]
