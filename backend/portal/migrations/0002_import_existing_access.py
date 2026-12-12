"""Reprise de l'ancien accès « entreprise » vers les comptes de l'espace client.

Règle : une entreprise = un compte ; une adresse e-mail = un compte = une entreprise.

- Les fiches qui avaient un mot de passe passent d'abord : leur e-mail devient le compte de
  l'entreprise et le hachage est recopié (la personne se connecte comme avant ; le code e-mail lui
  sera demandé sur son premier appareil).
- Puis les autres fiches qui ont un e-mail, et enfin, pour les fiches encore sans compte, le premier
  contact d'annonceur rattaché : compte sans mot de passe, à activer par « Mot de passe oublié » ou
  par une invitation renvoyée depuis la fiche.
- Une adresse déjà rattachée à une autre entreprise n'est pas rattachée une seconde fois.
"""

from django.db import migrations
from django.utils import timezone


def _norm(email):
    return (email or "").strip().lower()


def forwards(apps, schema_editor):
    Client = apps.get_model("crm", "Client")
    Contact = apps.get_model("crm", "Contact")
    PortalUser = apps.get_model("portal", "PortalUser")
    PortalMembership = apps.get_model("portal", "PortalMembership")
    now = timezone.now()
    active = PortalMembership.objects.filter(revoked_at__isnull=True)
    taken_clients = set(active.values_list("client_id", flat=True))
    taken_emails = {_norm(e) for e in active.values_list("user__email", flat=True)}

    def attach(client_id, email, full_name="", phone="", password_hash=""):
        if client_id in taken_clients or email in taken_emails:
            return
        user = PortalUser.objects.filter(email__iexact=email).first()
        if user is None:
            user = PortalUser.objects.create(email=email, full_name=(full_name or "")[:150], phone=(phone or "")[:30])
        if password_hash and not user.password_hash:
            user.password_hash = password_hash
            user.password_changed_at = now
            user.email_verified_at = now
            user.save(update_fields=["password_hash", "password_changed_at", "email_verified_at"])
        PortalMembership.objects.get_or_create(user=user, client_id=client_id)
        taken_clients.add(client_id)
        taken_emails.add(email)

    clients = [c for c in Client.objects.exclude(email__isnull=True).exclude(email="").iterator() if _norm(c.email)]
    clients.sort(key=lambda c: (not c.password_hash, c.created_at, str(c.pk)))  # anciens accès avec mot de passe d'abord
    for client in clients:
        attach(client.pk, _norm(client.email), client.full_name or "", getattr(client, "phone", "") or "",
               client.password_hash or "")

    contacts = (Contact.objects.filter(deleted_at__isnull=True, advertiser__client__isnull=False)
                .exclude(email="").select_related("advertiser").order_by("created_at", "id"))
    for contact in contacts.iterator():
        email = _norm(contact.email)
        if email:
            attach(contact.advertiser.client_id, email, contact.full_name, contact.phone or "")


class Migration(migrations.Migration):
    dependencies = [("portal", "0001_initial")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
