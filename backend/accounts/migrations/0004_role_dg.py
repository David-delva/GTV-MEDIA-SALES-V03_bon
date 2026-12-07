from django.db import migrations, models


def viewer_to_dg(apps, schema_editor):
    apps.get_model("accounts", "User").objects.filter(role="VIEWER").update(role="DG")


def dg_to_viewer(apps, schema_editor):
    apps.get_model("accounts", "User").objects.filter(role="DG").update(role="VIEWER")


class Migration(migrations.Migration):
    """Le rôle « Lecteur » devient « Directeur général » : même lecture seule, mais sur tout."""

    dependencies = [("accounts", "0003_remove_user_phone_number")]

    operations = [
        migrations.AlterField(
            model_name="user",
            name="role",
            field=models.CharField(
                choices=[("ADMIN", "Administrateur"), ("COMMERCIAL", "Commercial"), ("DG", "Directeur général")],
                max_length=20,
            ),
        ),
        migrations.RunPython(viewer_to_dg, dg_to_viewer),
    ]
