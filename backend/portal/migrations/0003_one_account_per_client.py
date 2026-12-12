"""Une entreprise = un compte ; une adresse e-mail (un compte) = une entreprise.

Les accès en double existants sont résolus en gardant le plus ancien : on parcourt les accès en cours
du plus ancien au plus récent ; un accès dont l'entreprise ou la personne est déjà prise est retiré
(``revoked_at``, rien n'est supprimé) et ses sessions sont fermées. Les contraintes sont posées par la migration suivante.
"""

from django.db import migrations
from django.utils import timezone


def accesses_to_revoke(rows):
    """``rows`` : (id, user_id, client_id) triés du plus ancien au plus récent -> ids à retirer."""
    taken_clients, taken_users, revoke = set(), set(), []
    for row_id, user_id, client_id in rows:
        if client_id in taken_clients or user_id in taken_users:
            revoke.append(row_id)
            continue
        taken_clients.add(client_id)
        taken_users.add(user_id)
    return revoke


def forwards(apps, schema_editor):
    Membership = apps.get_model("portal", "PortalMembership")
    Session = apps.get_model("portal", "PortalSession")
    rows = Membership.objects.filter(revoked_at__isnull=True).order_by("created_at", "id")
    revoke = accesses_to_revoke(rows.values_list("id", "user_id", "client_id"))
    if not revoke:
        return
    now = timezone.now()
    for membership in Membership.objects.filter(pk__in=revoke):
        Session.objects.filter(user_id=membership.user_id, client_id=membership.client_id,
                               revoked_at__isnull=True).update(revoked_at=now)
    Membership.objects.filter(pk__in=revoke).update(revoked_at=now)


class Migration(migrations.Migration):

    dependencies = [
        ('crm', '0009_remove_client_portal_password'),
        ('portal', '0002_import_existing_access'),
    ]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
