"""Contraintes : une entreprise = un compte ; une adresse e-mail (un compte) = une entreprise."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('portal', '0003_one_account_per_client'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='portalmembership',
            name='invited_by_member',
        ),
        migrations.AddConstraint(
            model_name='portalmembership',
            constraint=models.UniqueConstraint(condition=models.Q(('revoked_at__isnull', True)), fields=('client',), name='uq_portal_one_account_per_client'),
        ),
        migrations.AddConstraint(
            model_name='portalmembership',
            constraint=models.UniqueConstraint(condition=models.Q(('revoked_at__isnull', True)), fields=('user',), name='uq_portal_one_client_per_account'),
        ),
    ]
