# backend/accounts/tests/test_accounts.py
"""Commande ``create_user`` et protection du dernier ADMIN actif."""

from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import transaction
from rest_framework.test import APIClient

from accounts.models import LastAdminError, Role, User

pytestmark = pytest.mark.django_db

PASSWORD = "Str0ng-Passw0rd!"


def make_user(role, email, **extra) -> User:
    return User.objects.create_user(email=email, password=PASSWORD, name="X", role=role, **extra)


# ── dernier ADMIN actif ──────────────────────────────────────────────────────
def test_dernier_admin_ne_peut_etre_ni_desactive_ni_retrograde_ni_supprime():
    admin = make_user(Role.ADMIN, "admin@gtv.ga")
    make_user(Role.COMMERCIAL, "co@gtv.ga")

    admin.is_active = False
    with pytest.raises(LastAdminError) as exc:
        admin.save()
    assert (exc.value.status, exc.value.code) == (409, "LAST_ADMIN")

    admin.is_active, admin.role = True, Role.VIEWER
    with pytest.raises(LastAdminError):
        admin.save()

    admin.refresh_from_db()
    with pytest.raises(LastAdminError):
        admin.delete()
    with pytest.raises(LastAdminError), transaction.atomic():
        User.objects.filter(pk=admin.pk).delete()
    admin.refresh_from_db()
    assert admin.is_active and admin.role == Role.ADMIN


def test_avec_un_deuxieme_admin_actif_c_est_permis():
    first = make_user(Role.ADMIN, "a1@gtv.ga")
    second = make_user(Role.ADMIN, "a2@gtv.ga")
    first.is_active = False
    first.save()  # a2 reste
    second.is_active = False
    with pytest.raises(LastAdminError):  # mais a2 est maintenant le dernier
        second.save()


def test_un_admin_deja_inactif_ou_un_non_admin_peut_etre_modifie_et_supprime():
    make_user(Role.ADMIN, "a1@gtv.ga")
    inactive_admin = make_user(Role.ADMIN, "a2@gtv.ga", is_active=False)
    commercial = make_user(Role.COMMERCIAL, "co@gtv.ga")
    inactive_admin.role = Role.VIEWER
    inactive_admin.save()
    commercial.is_active = False
    commercial.save()
    commercial.delete()


def test_la_connexion_ne_declenche_pas_la_garde(settings):
    admin = make_user(Role.ADMIN, "admin@gtv.ga")
    c = APIClient(enforce_csrf_checks=True)
    c.get("/api/auth/csrf")
    r = c.post(
        "/api/auth/login",
        {"email": admin.email, "password": PASSWORD},
        format="json",
        HTTP_X_CSRFTOKEN=c.cookies["csrftoken"].value,
    )
    assert r.status_code == 200


# ── create_user ──────────────────────────────────────────────────────────────
def run(*args, **env) -> str:
    out = StringIO()
    call_command("create_user", *args, stdout=out)
    return out.getvalue()


def test_create_user_mot_de_passe_genere_affiche_une_fois(monkeypatch):
    monkeypatch.delenv("NEW_USER_PASSWORD", raising=False)
    out = run("--email", "Nouveau@GTV.ga", "--name", "  Nouveau  ", "--role", "admin")
    user = User.objects.get(email="nouveau@gtv.ga")
    assert (user.name, user.role, user.is_active) == ("Nouveau", Role.ADMIN, True)
    generated = out.split(": ")[-1].strip()
    assert len(generated) >= 10 and user.check_password(generated)


def test_create_user_avec_mot_de_passe_en_variable_d_environnement(monkeypatch):
    monkeypatch.setenv("NEW_USER_PASSWORD", PASSWORD)
    out = run("--email", "a@gtv.ga", "--name", "A")
    assert User.objects.get(email="a@gtv.ga").check_password(PASSWORD)
    assert User.objects.get(email="a@gtv.ga").role == Role.COMMERCIAL  # défaut
    assert PASSWORD not in out and "généré" not in out


@pytest.mark.parametrize(
    ("password", "fragment"),
    [("court", "entre 10 et 128"), ("x" * 129, "entre 10 et 128"), ("password123", "refusé")],
)
def test_create_user_refuse_les_mots_de_passe_faibles(monkeypatch, password, fragment):
    monkeypatch.setenv("NEW_USER_PASSWORD", password)
    with pytest.raises(CommandError, match=fragment):
        run("--email", "a@gtv.ga", "--name", "A")
    assert not User.objects.exists()


def test_create_user_refuse_doublon_insensible_a_la_casse_role_et_email_invalides(monkeypatch):
    monkeypatch.delenv("NEW_USER_PASSWORD", raising=False)
    run("--email", "a@gtv.ga", "--name", "A")
    with pytest.raises(CommandError, match="existe déjà"):
        run("--email", "A@GTV.GA", "--name", "B")
    with pytest.raises(CommandError):
        run("--email", "a2@gtv.ga", "--name", "B", "--role", "SUPERBOSS")
    with pytest.raises(CommandError, match="Email invalide"):
        run("--email", "pas-un-email", "--name", "B")
    assert User.objects.count() == 1
