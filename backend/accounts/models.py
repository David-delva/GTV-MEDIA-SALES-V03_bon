# backend/accounts/models.py
"""Utilisateurs (C1) — remplace la table SQL ``user`` (002, 005).

Pas de ``password_version`` (SQL 007) : Django invalide les sessions via
``get_session_auth_hash()`` quand le mot de passe change, et rejette les comptes inactifs.
"""

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models, transaction
from django.db.models.functions import Lower
from django.db.models.signals import pre_delete
from django.dispatch import receiver

from core.errors import AppError
from core.models import UUIDModel


class Role(models.TextChoices):
    ADMIN = "ADMIN", "Administrateur"
    COMMERCIAL = "COMMERCIAL", "Commercial"
    VIEWER = "VIEWER", "Lecteur"


class LastAdminError(AppError):
    """Tentative de désactiver, rétrograder ou supprimer le dernier ADMIN actif (I4)."""

    def __init__(self) -> None:
        super().__init__(
            409, "LAST_ADMIN", "Impossible : il doit rester au moins un administrateur actif."
        )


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
        update_fields = kwargs.get("update_fields")
        touches_status = update_fields is None or {"role", "is_active"} & set(update_fields)
        if self._state.adding or not touches_status:
            super().save(*args, **kwargs)
            return
        # Garde « dernier ADMIN actif » : verrou sur les autres admins pour éviter que deux
        # désactivations simultanées ne vident la liste.
        with transaction.atomic():
            previous = type(self).objects.filter(pk=self.pk).values("role", "is_active").first()
            was_active_admin = (
                bool(previous) and previous["role"] == Role.ADMIN and previous["is_active"]
            )
            stays_active_admin = self.role == Role.ADMIN and self.is_active
            if (
                was_active_admin
                and not stays_active_admin
                and not _other_active_admin_exists(self.pk)
            ):
                raise LastAdminError()
            super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        # Contrôle AVANT le collecteur Django : une exception levée depuis le signal
        # ``pre_delete`` marquerait la transaction englobante comme « à annuler ».
        with transaction.atomic():
            if (
                self.role == Role.ADMIN
                and self.is_active
                and not _other_active_admin_exists(self.pk)
            ):
                raise LastAdminError()
            return super().delete(*args, **kwargs)

    @property
    def is_staff(self) -> bool:
        """Accès à l'admin Django : réservé au rôle ADMIN (Q8)."""
        return self.role == Role.ADMIN

    def __str__(self) -> str:
        return self.email


def _other_active_admin_exists(excluded_pk) -> bool:
    rows = (
        User.objects.select_for_update()
        .filter(role=Role.ADMIN, is_active=True)
        .exclude(pk=excluded_pk)
        .values_list("pk", flat=True)[:1]
    )
    return bool(list(rows))


@receiver(pre_delete, sender=User)
def protect_last_admin_on_delete(sender, instance, **kwargs):
    """Filet de sécurité pour ``QuerySet.delete()`` (``User.delete()`` contrôle déjà en amont).

    Si ce signal lève l'erreur, la transaction englobante est marquée « à annuler » : entourer
    l'appel d'un ``transaction.atomic()`` s'il est fait dans un bloc atomique.

    Limites : ``QuerySet.update(is_active=False)`` ne passe pas par ``save()`` (à éviter pour
    les comptes), et la suppression en masse de TOUS les admins à la fois n'est pas détectée.
    """
    if (
        instance.role == Role.ADMIN
        and instance.is_active
        and not _other_active_admin_exists(instance.pk)
    ):
        raise LastAdminError()
