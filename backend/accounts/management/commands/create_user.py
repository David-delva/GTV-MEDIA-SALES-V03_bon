# backend/accounts/management/commands/create_user.py
"""Création d'un compte (le premier ADMIN notamment).

    python manage.py create_user --email admin@gtv.ga --name "Admin GTV" --role ADMIN

Mot de passe : variable d'environnement ``NEW_USER_PASSWORD`` (10 à 128 caractères), sinon un
mot de passe aléatoire est généré et affiché UNE seule fois. Jamais en argument de commande :
il finirait dans l'historique du shell.
"""

import os
import secrets

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import IntegrityError

from accounts.models import Role, User, normalize_email

PASSWORD_MIN, PASSWORD_MAX = 10, 128


class Command(BaseCommand):
    help = "Crée un compte utilisateur (mot de passe via NEW_USER_PASSWORD ou généré)."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--name", required=True)
        parser.add_argument("--role", type=str.upper, default=Role.COMMERCIAL, choices=Role.values)

    def handle(self, *args, **options):
        email = normalize_email(options["email"])
        name = options["name"].strip()
        role = options["role"]

        try:
            validate_email(email)
        except ValidationError as exc:
            raise CommandError("Email invalide") from exc
        if len(email) > 150:
            raise CommandError("Email trop long (150 caractères max)")
        if not name or len(name) > 100:
            raise CommandError("Le nom est obligatoire (100 caractères max)")
        if User.objects.filter(email__iexact=email).exists():
            raise CommandError(f"Un compte existe déjà avec l'email {email}")

        provided = os.environ.get("NEW_USER_PASSWORD")
        if provided is not None and not PASSWORD_MIN <= len(provided) <= PASSWORD_MAX:
            raise CommandError(
                f"NEW_USER_PASSWORD doit faire entre {PASSWORD_MIN} et {PASSWORD_MAX} caractères"
            )
        password = provided if provided is not None else secrets.token_urlsafe(12)

        try:
            validate_password(password, user=User(email=email, name=name))
        except ValidationError as exc:
            raise CommandError("Mot de passe refusé : " + " ".join(exc.messages)) from exc

        try:
            User.objects.create_user(email=email, password=password, name=name, role=role)
        except IntegrityError as exc:  # course avec une création simultanée
            raise CommandError(f"Un compte existe déjà avec l'email {email}") from exc

        self.stdout.write(f"Compte créé : {email} ({role})")
        if provided is None:
            self.stdout.write(
                f"Mot de passe généré (à noter maintenant, non récupérable) : {password}"
            )
