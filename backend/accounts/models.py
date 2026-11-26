"""Utilisateurs (C1) — remplace la table SQL ``user`` (002, 005).

Pas de ``password_version`` (SQL 007) : Django invalide les sessions via
``get_session_auth_hash()`` quand le mot de passe change, et rejette les comptes inactifs.
"""

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.db.models.functions import Lower

from core.models import UUIDModel


class Role(models.TextChoices):
    ADMIN = "ADMIN", "Administrateur"
    COMMERCIAL = "COMMERCIAL", "Commercial"
    VIEWER = "VIEWER", "Lecteur"


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


class UserManager(BaseUserManager):
    use_in_migrations = True

    def get_by_natural_key(self, username):
        return super().get_by_natural_key(normalize_email(username))

    def _create_user(self, email, password, **extra_fields):
        email = normalize_email(email)
        if not email:
            raise ValueError("L'adresse e-mail est obligatoire.")
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("role", Role.VIEWER)  # moindre privilège par défaut
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields["role"] = Role.ADMIN
        extra_fields["is_superuser"] = True
        return self._create_user(email, password, **extra_fields)


class User(UUIDModel, AbstractBaseUser, PermissionsMixin):
    email = models.EmailField(max_length=150, unique=True)
    name = models.CharField(max_length=100)
    role = models.CharField(max_length=20, choices=Role.choices)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    phone_number = models.CharField(max_length=100, null=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["name"]

    class Meta:
        constraints = [
            # Unicité insensible à la casse (SQL 005). ``unique=True`` ci-dessus reste nécessaire :
            # le contrôle auth.E003 de Django n'accepte pas une contrainte sur expression seule.
            models.UniqueConstraint(Lower("email"), name="uq_user_email_ci"),
        ]

    def save(self, *args, **kwargs):
        self.email = normalize_email(self.email)
        super().save(*args, **kwargs)

    @property
    def is_staff(self) -> bool:
        """Accès à l'admin Django : réservé au rôle ADMIN (Q8)."""
        return self.role == Role.ADMIN

    def __str__(self) -> str:
        return self.email
