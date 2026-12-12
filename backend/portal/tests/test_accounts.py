"""Comptes nominatifs de l'espace client : invitation, connexion avec code e-mail, appareils,
sessions, mot de passe oublié et gestion côté GTV (une entreprise = un compte = une adresse)."""

from datetime import timedelta

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Role
from billing.tests.helpers import make_quote, sales_context
from core.models import AuditLog
from core.tests.factories import client_for, create_client, create_user
from portal.models import (
    PortalDevice,
    PortalLoginEvent,
    PortalMembership,
    PortalOtp,
    PortalSession,
    PortalUser,
)
from portal.tests.helpers import (
    ACTIVATION,
    PASSWORD,
    RESET,
    last_code,
    portal_api,
    portal_member,
    trust_device,
)

pytestmark = pytest.mark.django_db

EMAIL = "awa@acme.ga"
NEW = "Autre-Secret-Portail-77"  # valeur de test uniquement


@pytest.fixture
def company():
    return create_client("ACME", email="compta@acme.ga")


def _login(api, email=EMAIL, password=PASSWORD, capture=None, **extra):
    body = {"email": email, "password": password, **extra}
    if capture is None:
        return api.post("/api/portal/login", body, format="json")
    with capture(execute=True):
        return api.post("/api/portal/login", body, format="json")


# ── connexion et code e-mail ────────────────────────────────────────────────


def test_connexion_avec_code_puis_appareil_retenu(
    company, mailoutbox, django_capture_on_commit_callbacks
):
    portal_member(company, EMAIL)
    api = APIClient()
    r = _login(api, capture=django_capture_on_commit_callbacks)
    assert r.status_code == 200 and r.json()["data"]["step"] == "otp"
    assert r.json()["data"]["email"].startswith("aw") and EMAIL not in r.json()["data"]["email"]
    assert api.get("/api/portal/me").status_code == 401  # pas de session avant le code
    code = last_code(mailoutbox)
    assert code not in str(list(PortalOtp.objects.values_list("code_hash", flat=True)))
    with django_capture_on_commit_callbacks(execute=True):
        r = api.post("/api/portal/otp/verify", {"code": code, "remember": True}, format="json")
    assert r.status_code == 200 and r.json()["data"]["step"] == "done", r.content
    assert "gtv_portal_device" in r.cookies and r.cookies["gtv_portal_device"]["httponly"]
    assert any(
        "Nouvelle connexion" in m.subject or "appareil" in m.subject.lower() for m in mailoutbox
    )
    assert api.get("/api/portal/me").json()["data"]["user"]["email"] == EMAIL

    # Déconnexion puis reconnexion sur le même appareil : pas de nouveau code.
    api.post("/api/portal/logout")
    mailoutbox.clear()
    r = _login(api, capture=django_capture_on_commit_callbacks)
    assert r.json()["data"]["step"] == "done" and mailoutbox == []
    # Un autre navigateur redemande le code.
    assert _login(APIClient()).json()["data"]["step"] == "otp"


def test_code_faux_cinq_fois_invalide(company, mailoutbox, django_capture_on_commit_callbacks):
    portal_member(company, EMAIL)
    api = APIClient()
    _login(api, capture=django_capture_on_commit_callbacks)
    code = last_code(mailoutbox)
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(4):
        r = api.post("/api/portal/otp/verify", {"code": wrong}, format="json")
        assert r.json()["error"]["code"] == "INVALID_OTP"
    r = api.post("/api/portal/otp/verify", {"code": wrong}, format="json")
    assert r.json()["error"]["code"] == "OTP_EXPIRED"
    r = api.post("/api/portal/otp/verify", {"code": code}, format="json")
    assert r.status_code == 400 and r.json()["error"]["code"] == "OTP_EXPIRED"
    assert api.get("/api/portal/me").status_code == 401


def test_renvoi_du_code_limite_a_une_fois_par_minute(
    company, mailoutbox, django_capture_on_commit_callbacks
):
    portal_member(company, EMAIL)
    api = APIClient()
    _login(api, capture=django_capture_on_commit_callbacks)
    r = api.post("/api/portal/otp/resend")
    assert r.status_code == 429 and r.json()["error"]["code"] == "OTP_TOO_SOON"
    PortalOtp.objects.update(created_at=timezone.now() - timedelta(seconds=61))
    with django_capture_on_commit_callbacks(execute=True):
        assert api.post("/api/portal/otp/resend").status_code == 202
    assert APIClient().post("/api/portal/otp/resend").json()["error"]["code"] == "LOGIN_EXPIRED"


def test_code_expire(company, mailoutbox, django_capture_on_commit_callbacks):
    portal_member(company, EMAIL)
    api = APIClient()
    _login(api, capture=django_capture_on_commit_callbacks)
    PortalOtp.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    r = api.post("/api/portal/otp/verify", {"code": last_code(mailoutbox)}, format="json")
    assert r.json()["error"]["code"] == "OTP_EXPIRED"


def test_adresse_inconnue_et_mot_de_passe_faux_meme_reponse(
    company, mailoutbox, django_capture_on_commit_callbacks
):
    portal_member(company, EMAIL)
    unknown = _login(
        APIClient(), email="inconnu@exemple.ga", capture=django_capture_on_commit_callbacks
    )
    wrong = _login(APIClient(), password="pas-le-bon", capture=django_capture_on_commit_callbacks)
    assert unknown.status_code == wrong.status_code == 400
    assert unknown.json()["error"] == wrong.json()["error"]
    assert mailoutbox == []
    assert PortalLoginEvent.objects.filter(
        outcome="UNKNOWN", email_tried="inconnu@exemple.ga"
    ).exists()


def test_verrouillage_apres_cinq_echecs(company, mailoutbox, django_capture_on_commit_callbacks):
    user = portal_member(company, EMAIL)
    api = APIClient()
    trust_device(api, user)
    for _ in range(5):
        _login(api, password="pas-le-bon", capture=django_capture_on_commit_callbacks)
    assert any("bloqu" in m.subject.lower() or "verrouill" in m.subject.lower() for m in mailoutbox)
    r = _login(api)  # même le bon mot de passe est refusé pendant le blocage
    assert r.status_code == 429 and r.json()["error"]["code"] == "ACCOUNT_LOCKED"
    PortalUser.objects.filter(pk=user.pk).update(locked_until=timezone.now() - timedelta(seconds=1))
    assert _login(api).json()["data"]["step"] == "done"


def test_compte_sans_entreprise_active_refuse(company):
    portal_member(company, EMAIL)
    company.is_active = False
    company.save()
    r = _login(APIClient())
    assert r.status_code == 403 and r.json()["error"]["code"] == "PORTAL_ACCESS_DISABLED"


def test_une_entreprise_un_compte_une_adresse_une_entreprise(company):
    other = create_client("Bravo SA", email="contact@bravo.ga")
    portal_member(company, EMAIL)
    staff = client_for(create_user(Role.COMMERCIAL))
    r = staff.post(f"/api/clients/{other.id}/portal-users", {"email": EMAIL.upper()})
    assert r.status_code == 409 and r.json()["error"]["code"] == "EMAIL_USED_ELSEWHERE"
    assert "ACME" in r.json()["error"]["message"]
    r = staff.post(f"/api/clients/{company.id}/portal-users", {"email": "autre@acme.ga"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "CLIENT_HAS_ACCOUNT"
    assert not PortalUser.objects.filter(email="autre@acme.ga").exists()
    with (
        pytest.raises(IntegrityError),
        transaction.atomic(),
    ):  # la base refuse aussi un second compte
        PortalMembership.objects.create(
            user=PortalUser.objects.create(email="x@acme.ga"), client=company
        )
    # Connexion : directement dans la seule entreprise du compte, sans choix.
    me = portal_api(company, EMAIL).get("/api/portal/me").json()["data"]
    assert me["client"]["name"] == "ACME" and "companies" not in me
    # Retirer l'accès libère l'entreprise et l'adresse.
    user = PortalUser.objects.get(email=EMAIL)
    assert staff.delete(f"/api/clients/{company.id}/portal-users/{user.id}").status_code == 204
    assert staff.post(f"/api/clients/{other.id}/portal-users", {"email": EMAIL}).status_code == 201
    assert (
        staff.post(
            f"/api/clients/{company.id}/portal-users", {"email": "autre@acme.ga"}
        ).status_code
        == 201
    )
    other_api = portal_api(other, EMAIL)
    assert other_api.get("/api/portal/me").json()["data"]["client"]["name"] == "Bravo SA"


def test_next_conserve_uniquement_les_chemins_de_l_espace_client(company):
    user = portal_member(company, EMAIL)
    api = APIClient()
    trust_device(api, user)
    assert (
        _login(api, next="/espace-client/devis/abc").json()["data"]["next"]
        == "/espace-client/devis/abc"
    )
    api.post("/api/portal/logout")
    assert _login(api, next="https://pirate.example").json()["data"]["next"] == ""
    api.post("/api/portal/logout")
    assert (
        _login(api, next="/campagne").json()["data"]["next"] == "/campagne"
    )  # retour au parcours annonceur
    api.post("/api/portal/logout")
    assert _login(api, next="/campagne//pirate.example").json()["data"]["next"] == ""


# ── sessions ─────────────────────────────────────────────────────────────────


def test_expiration_apres_inactivite_et_duree_maximale(company):
    api = portal_api(company, EMAIL)
    assert api.get("/api/portal/me").status_code == 200
    PortalSession.objects.update(last_seen_at=timezone.now() - timedelta(minutes=31))
    assert api.get("/api/portal/me").status_code == 401

    api = portal_api(company, EMAIL)
    PortalSession.objects.filter(revoked_at__isnull=True).update(
        created_at=timezone.now() - timedelta(hours=9)
    )
    assert api.get("/api/portal/me").status_code == 401


def test_session_revoquee_donne_401(company):
    api = portal_api(company, EMAIL)
    PortalSession.objects.update(revoked_at=timezone.now())
    assert api.get("/api/portal/me").status_code == 401


def test_acces_retire_coupe_la_session(company):
    api = portal_api(company, EMAIL)
    PortalMembership.objects.update(revoked_at=timezone.now())
    assert api.get("/api/portal/me").status_code == 401


def test_mon_compte_appareils_et_sessions(company):
    first = portal_api(company, EMAIL)
    second = portal_api(company, EMAIL)
    account = first.get("/api/portal/account").json()["data"]
    assert account["profile"]["email"] == EMAIL
    assert len(account["sessions"]) == 2 and sum(s["current"] for s in account["sessions"]) == 1
    assert account["events"][0]["outcome"] == "SUCCESS"
    current = next(s for s in account["sessions"] if s["current"])
    assert first.delete(f"/api/portal/account/sessions/{current['id']}").status_code == 400
    assert first.post("/api/portal/account/sessions").json()["data"]["closed"] == 1
    assert (
        second.get("/api/portal/me").status_code == 401
        and first.get("/api/portal/me").status_code == 200
    )

    device = account["devices"][0]
    assert first.delete(f"/api/portal/account/devices/{device['id']}").status_code == 204
    assert not PortalDevice.objects.filter(pk=device["id"], revoked_at__isnull=True).exists()

    r = first.patch(
        "/api/portal/account", {"fullName": "Awa Mbala", "phone": "+241 01"}, format="json"
    )
    assert r.status_code == 200 and r.json()["data"]["fullName"] == "Awa Mbala"
    assert first.patch("/api/portal/account", {"fullName": "  "}, format="json").status_code == 400


def test_changer_son_mot_de_passe_ferme_les_autres_sessions(
    company, mailoutbox, django_capture_on_commit_callbacks
):
    first = portal_api(company, EMAIL)
    second = portal_api(company, EMAIL)
    url = "/api/portal/account/password"
    wrong = first.post(url, {"currentPassword": "faux", "newPassword": NEW}, format="json")
    assert wrong.json()["error"]["code"] == "WRONG_PASSWORD"
    weak = first.post(
        url, {"currentPassword": PASSWORD, "newPassword": "1234567890"}, format="json"
    )
    assert weak.json()["error"]["code"] == "WEAK_PASSWORD"
    with django_capture_on_commit_callbacks(execute=True):
        ok = first.post(url, {"currentPassword": PASSWORD, "newPassword": NEW}, format="json")
    assert ok.status_code == 204, ok.content
    assert (
        first.get("/api/portal/me").status_code == 200
        and second.get("/api/portal/me").status_code == 401
    )
    assert _login(APIClient(), password=PASSWORD).status_code == 400
    assert _login(APIClient(), password=NEW).status_code == 200


# ── mot de passe oublié ──────────────────────────────────────────────────────


def test_mot_de_passe_oublie_revoque_sessions_et_appareils(
    company, mailoutbox, django_capture_on_commit_callbacks
):
    api = portal_api(company, EMAIL)
    with django_capture_on_commit_callbacks(execute=True):
        r = APIClient().post("/api/portal/password/forgot", {"email": EMAIL}, format="json")
    assert r.status_code == 202
    token = RESET.search(mailoutbox[-1].body).group(1)
    assert APIClient().get(f"/api/portal/password/reset/{token}").json()["data"]["email"] == EMAIL
    with django_capture_on_commit_callbacks(execute=True):
        r = APIClient().post(
            f"/api/portal/password/reset/{token}", {"password": NEW}, format="json"
        )
    assert r.status_code == 204, r.content
    assert api.get("/api/portal/me").status_code == 401
    assert not PortalDevice.objects.filter(revoked_at__isnull=True).exists()
    assert any(
        "mot de passe" in m.subject.lower() and "modifi" in m.subject.lower() for m in mailoutbox
    )
    again = APIClient().post(
        f"/api/portal/password/reset/{token}", {"password": NEW}, format="json"
    )
    assert again.json()["error"]["code"] == "INVALID_LINK"  # usage unique
    assert _login(APIClient(), password=NEW).json()["data"]["step"] == "otp"


def test_mot_de_passe_oublie_adresse_inconnue_meme_reponse(
    company, mailoutbox, django_capture_on_commit_callbacks
):
    with django_capture_on_commit_callbacks(execute=True):
        r = APIClient().post(
            "/api/portal/password/forgot", {"email": "inconnu@exemple.ga"}, format="json"
        )
    assert r.status_code == 202 and mailoutbox == []


# ── invitation, collègues, côté GTV ──────────────────────────────────────────


def test_invitation_par_gtv_puis_activation(
    company, mailoutbox, django_capture_on_commit_callbacks
):
    staff = client_for(create_user(Role.COMMERCIAL))
    with django_capture_on_commit_callbacks(execute=True):
        r = staff.post(
            f"/api/clients/{company.id}/portal-users",
            {"email": "Boris@Acme.ga", "fullName": "Boris"},
        )
    assert r.status_code == 201, r.content
    assert r.json()["data"][0]["status"] == "INVITED"
    token = ACTIVATION.search(mailoutbox[-1].body).group(1)
    peek = APIClient().get(f"/api/portal/activate/{token}").json()["data"]
    assert peek["email"] == "boris@acme.ga" and peek["company"] == "ACME"
    weak = APIClient().post(
        f"/api/portal/activate/{token}", {"password": "boris@acme", "fullName": "Boris"}
    )
    assert weak.status_code == 400
    api = APIClient()
    r = api.post(
        f"/api/portal/activate/{token}", {"password": NEW, "fullName": "Boris Obame"}, format="json"
    )
    assert r.status_code == 200 and r.json()["data"]["step"] == "done", r.content
    assert api.get("/api/portal/me").json()["data"]["user"]["fullName"] == "Boris Obame"
    assert (
        APIClient().post(f"/api/portal/activate/{token}", {"password": NEW}).json()["error"]["code"]
        == "INVALID_LINK"
    )
    users = staff.get(f"/api/clients/{company.id}/portal-users").json()["data"]
    assert users[0]["status"] == "ACTIVE" and users[0]["lastLoginAt"]
    assert AuditLog.objects.filter(action="PORTAL_USER_INVITED").exists()
    dup = staff.post(f"/api/clients/{company.id}/portal-users", {"email": "boris@acme.ga"})
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "ALREADY_MEMBER"


def test_gtv_renvoie_retire_et_deconnecte(company, mailoutbox, django_capture_on_commit_callbacks):
    staff = client_for(create_user(Role.ADMIN))
    invited = PortalUser.objects.create(email="nouveau@acme.ga")
    PortalMembership.objects.create(user=invited, client=company)
    with django_capture_on_commit_callbacks(execute=True):
        assert (
            staff.post(f"/api/clients/{company.id}/portal-users/{invited.id}/resend").status_code
            == 202
        )
    assert ACTIVATION.search(mailoutbox[-1].body)
    assert (
        staff.delete(f"/api/clients/{company.id}/portal-users/{invited.id}").status_code == 204
    )  # libère la fiche

    api = portal_api(company, EMAIL)
    user = PortalUser.objects.get(email=EMAIL)
    r = staff.post(f"/api/clients/{company.id}/portal-users/{user.id}/resend")
    assert r.json()["error"]["code"] == "ALREADY_ACTIVATED"
    assert (
        staff.delete(f"/api/clients/{company.id}/portal-users/{user.id}/sessions").json()["data"][
            "closed"
        ]
        == 1
    )
    assert api.get("/api/portal/me").status_code == 401
    assert not PortalDevice.objects.filter(user=user, revoked_at__isnull=True).exists()

    api = portal_api(company, EMAIL)
    assert staff.delete(f"/api/clients/{company.id}/portal-users/{user.id}").status_code == 204
    assert api.get("/api/portal/me").status_code == 401
    assert _login(APIClient()).json()["error"]["code"] == "PORTAL_ACCESS_DISABLED"
    dg = client_for(create_user(Role.DG))
    assert dg.get(f"/api/clients/{company.id}/portal-users").status_code == 200
    assert (
        dg.post(f"/api/clients/{company.id}/portal-users", {"email": "x@acme.ga"}).status_code
        == 403
    )


def test_l_apercu_admin_reste_en_lecture_seule(company):
    admin = client_for(create_user(Role.ADMIN))
    r = admin.post(f"/api/clients/{company.id}/portal-access")
    assert r.status_code == 200, r.content
    assert admin.get("/api/portal/me").status_code == 200
    assert admin.get("/api/portal/account").status_code in (401, 403)
    assert (
        admin.patch("/api/portal/company", {"phone": "+24101020304"}, format="json").status_code
        == 403
    )


# ── documents et routes supprimées ───────────────────────────────────────────


def test_e_mail_de_document_sans_jeton_de_connexion(mailoutbox, django_capture_on_commit_callbacks):
    ctx = sales_context()
    mailoutbox.clear()
    quote = make_quote(ctx, send=False)
    with django_capture_on_commit_callbacks(execute=True):
        ctx["api"].post(f"/api/quotes/{quote['id']}/send", {})
    mail = mailoutbox[-1]
    assert f"/espace-client/devis/{quote['id']}" in mail.body
    assert "/espace-client/connexion/" not in mail.body
    token = ACTIVATION.search(mail.body).group(1)  # destinataire sans compte : lien d'activation
    api = APIClient()
    r = api.post(f"/api/portal/activate/{token}", {"password": NEW}, format="json")
    assert r.status_code == 200, r.content
    assert api.get(f"/api/portal/quotes/{quote['id']}").status_code == 200
    # Compte activé : l'e-mail suivant n'a plus de lien d'activation.
    mailoutbox.clear()
    second = make_quote(ctx, send=False)
    with django_capture_on_commit_callbacks(execute=True):
        ctx["api"].post(f"/api/quotes/{second['id']}/send", {})
    assert ACTIVATION.search(mailoutbox[-1].body) is None


@pytest.mark.parametrize(
    "url",
    [
        "/api/portal/login-request",
        "/api/portal/password-request",
        "/api/portal/login-password",
        "/api/portal/members",
        "/api/portal/select-company",
    ],
)
def test_anciennes_routes_supprimees(url):
    assert APIClient().post(url, {"email": EMAIL}, format="json").status_code == 404
