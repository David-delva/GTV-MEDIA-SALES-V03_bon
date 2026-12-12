"""Reprise de l'existant : chaque client reçoit pour responsable le propriétaire actif de son
dossier le plus récent, à défaut le créateur actif de son devis le plus récent."""

from django.db import migrations
from django.utils import timezone


def backfill(apps, schema_editor):
    Client = apps.get_model("crm", "Client")
    ClientAssignment = apps.get_model("crm", "ClientAssignment")
    Project = apps.get_model("projects", "Project")
    Quote = apps.get_model("quotes", "Quote")
    now = timezone.now()
    for client in Client.objects.filter(account_manager__isnull=True):
        project = (Project.objects.filter(client=client, owner__is_active=True)
                   .order_by("-created_at").first())
        manager_id = project.owner_id if project else None
        if manager_id is None:
            quote = (Quote.objects.filter(client=client, created_by__isnull=False, created_by__is_active=True)
                     .order_by("-created_at").first())
            manager_id = quote.created_by_id if quote else None
        if manager_id is None:
            continue
        client.account_manager_id = manager_id
        client.account_manager_since = now
        client.save(update_fields=["account_manager", "account_manager_since"])
        ClientAssignment.objects.create(client=client, new_id=manager_id, source="BACKFILL",
                                        reason="Reprise : responsable du dernier dossier")


class Migration(migrations.Migration):
    dependencies = [
        ("crm", "0007_client_account_manager"),
        ("projects", "0001_initial"),
        ("quotes", "0008_remove_quote_capacity_override_reason"),
    ]

    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
