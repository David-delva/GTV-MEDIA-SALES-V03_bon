# backend/core/tests/test_permissions_matrix.py
"""Permissions par rôle sur CHAQUE route de l'API (tâche N9).

Deux garde-fous complémentaires :

1. ``test_toutes_les_routes_sont_classees`` : le test parcourt le résolveur d'URL Django. Une
   nouvelle route non déclarée dans ``POLICY`` fait échouer la suite : impossible d'ajouter un
   endpoint sans décider qui peut l'appeler.
2. ``test_matrice_des_acces`` : pour chaque route et CHAQUE méthode HTTP qu'elle implémente, on
   appelle avec un visiteur anonyme, puis un ADMIN, un COMMERCIAL et un DG connectés, et l'on
   vérifie que l'accès est accepté ou refusé selon la politique (401 anonyme, 403 rôle
   insuffisant). Un accès « accepté » signifie simplement que la permission ne bloque pas : la
   réponse peut ensuite être 400/404/405 puisque les paramètres sont factices.

Politiques :
    PUBLIC          tout le monde, y compris anonyme
    AUTHENTICATED   tout utilisateur connecté (ADMIN, COMMERCIAL, DG)
    WRITERS         ADMIN + COMMERCIAL ; DG lecture seule
    ADMIN           ADMIN uniquement
    PORTAL          espace client : session CLIENT obligatoire ; anonyme ET comptes GTV -> 401
Une route peut avoir une politique par méthode (ex. ``GET`` ouvert, ``POST`` réservé).
"""

import uuid

import pytest
from django.urls import URLPattern, URLResolver, get_resolver, reverse

from accounts.models import Role
from core.tests.factories import client_for, create_user

pytestmark = pytest.mark.django_db

PUBLIC = "public"
AUTHENTICATED = "authenticated"
WRITERS = "writers"
COMMERCIAL_ONLY = "commercial_only"  # partage d'accès : ADMIN et DG voient déjà tout
READERS = "readers"  # lecture : ADMIN, COMMERCIAL et DG ; écriture réservée à WRITERS
ADMIN = "admin"
PORTAL = "portal"

ALLOWED_ROLES = {
    PUBLIC: {None, Role.ADMIN, Role.COMMERCIAL, Role.DG},
    AUTHENTICATED: {Role.ADMIN, Role.COMMERCIAL, Role.DG},
    WRITERS: {Role.ADMIN, Role.COMMERCIAL},
    READERS: {Role.ADMIN, Role.COMMERCIAL, Role.DG},
    COMMERCIAL_ONLY: {Role.COMMERCIAL},
    ADMIN: {Role.ADMIN},
    PORTAL: set(),
}

# nom de route → politique (str) ou {méthode: politique}
POLICY: dict[str, str | dict[str, str]] = {
    # transverse + authentification
    "health": PUBLIC,
    "auth-csrf": PUBLIC,
    "auth-login": PUBLIC,
    "auth-logout": PUBLIC,
    "auth-me": AUTHENTICATED,
    "auth-password": AUTHENTICATED,
    "delegations": COMMERCIAL_ONLY,
    "delegation-colleagues": COMMERCIAL_ONLY,
    "delegation-detail": COMMERCIAL_ONLY,
    # catalogue, tarifs, audience, scoring (partie J)
    "formats": AUTHENTICATED,
    "admin-formats": ADMIN,
    "admin-format-detail": ADMIN,
    "admin-format-image": ADMIN,
    "public-format-image": PUBLIC,
    "rate-cards-active": AUTHENTICATED,
    "rate-card-detail": {"get": AUTHENTICATED, "patch": ADMIN, "delete": ADMIN},
    "rate-cards-create": ADMIN,
    "rate-cards-activate": ADMIN,
    "rate-cards-duplicate": ADMIN,
    "admin-rate-cards": ADMIN,
    "admin-rate-card-lines": ADMIN,
    "admin-rate-card-line": ADMIN,
    "assistant-offers": ADMIN,
    "assistant-offer": ADMIN,
    "trash": READERS,
    "trash-restore": WRITERS,
    "trash-item": WRITERS,
    "trash-empty": WRITERS,
    "audience-segments": {"get": AUTHENTICATED, "post": WRITERS},
    "audience-segments-all": AUTHENTICATED,
    "scoring-batch": AUTHENTICATED,
    # clients, projets, administration (partie K)
    "clients": {"get": AUTHENTICATED, "post": WRITERS},
    "admin-clients": ADMIN,
    "admin-clients-reassign": ADMIN,
    "account-managers": AUTHENTICATED,
    "client-assign": ADMIN,
    "client-claim": WRITERS,
    "client-assignments": AUTHENTICATED,
    "admin-client-detail": ADMIN,
    "admin-client-active": ADMIN,
    "projects": {"get": AUTHENTICATED, "post": WRITERS},
    "project-detail": {"get": AUTHENTICATED, "patch": WRITERS},
    "project-simulations": {"get": AUTHENTICATED, "post": WRITERS},
    "project-status": WRITERS,
    "project-submit": WRITERS,
    "project-follow-ups": {"get": AUTHENTICATED, "post": WRITERS},
    "project-follow-up": WRITERS,
    "admin-users": ADMIN,
    "admin-user-detail": ADMIN,
    "admin-user-active": ADMIN,
    "admin-dashboard": ADMIN,
    # espace visiteur (partie L) : public ; boîte de réception interne = données personnelles
    "public-catalog": PUBLIC,
    "public-scoring-batch": PUBLIC,
    "public-quote-create": PUBLIC,
    "public-quote-track": PUBLIC,
    "visitor-inbox": READERS,
    "visitor-inbox-delete": WRITERS,
    "visitor-inbox-status": WRITERS,
    "visitor-inbox-convert": WRITERS,
    "visitor-inbox-quote": WRITERS,
    # partie R : fiche entreprise, devis, facturation, tableau de bord
    "client-detail": {"get": AUTHENTICATED, "patch": WRITERS},
    "client-contacts": {"get": AUTHENTICATED, "post": WRITERS},
    "client-contact-detail": WRITERS,
    "quotes": {"get": AUTHENTICATED, "post": WRITERS},
    "billing-tva": AUTHENTICATED,
    "export-table": AUTHENTICATED,
    "import-clients": WRITERS,
    "admin-import-formats": ADMIN,
    "admin-import-rate-lines": ADMIN,
    "quote-detail": {"get": AUTHENTICATED, "patch": WRITERS, "delete": WRITERS},
    "quote-send": WRITERS,
    "quote-decision": WRITERS,
    "quote-pdf": AUTHENTICATED,
    "project-quotes": {"get": AUTHENTICATED, "post": WRITERS},
    "ad-breaks": {"get": AUTHENTICATED, "post": ADMIN},
    "ad-break-options": AUTHENTICATED,
    "quote-schedule": WRITERS,
    "quote-cancel": ADMIN,
    "rundown": AUTHENTICATED,
    "ad-break-detail": ADMIN,
    "public-ad-breaks": PUBLIC,
    "availability": AUTHENTICATED,
    "availability-detail": AUTHENTICATED,
    "availability-capacities": {"get": AUTHENTICATED, "put": ADMIN},
    "quote-invoice": WRITERS,
    "invoices": AUTHENTICATED,
    "invoice-detail": AUTHENTICATED,
    "invoice-send": WRITERS,
    "invoice-pdf": AUTHENTICATED,
    "invoice-credit-note": ADMIN,
    "invoice-payments": ADMIN,
    "payments": AUTHENTICATED,
    "payment-receipt": AUTHENTICATED,
    "payment-confirm": ADMIN,
    "payment-cancel": ADMIN,
    "admin-billing-settings": ADMIN,
    "sales-dashboard": AUTHENTICATED,
    "message-threads": READERS,
    "client-messages": {"get": READERS, "post": WRITERS},
    "client-portal-access": ADMIN,
    # espace client (partie R5) : connexion publique, le reste exige la session client
    "client-portal-users": {"get": READERS, "post": WRITERS},
    "client-portal-user": WRITERS,
    "client-portal-user-resend": WRITERS,
    "client-portal-user-sessions": WRITERS,
    "portal-login": PUBLIC,
    "portal-otp-verify": PUBLIC,
    "portal-otp-resend": PUBLIC,
    "portal-activate": PUBLIC,
    "portal-password-forgot": PUBLIC,
    "portal-password-reset": PUBLIC,
    "portal-account": PORTAL,
    "portal-password": PORTAL,
    "portal-device": PORTAL,
    "portal-sessions": PORTAL,
    "portal-session": PORTAL,
    "portal-logout": PUBLIC,
    "portal-me": PORTAL,
    "portal-updates": PORTAL,
    "portal-company": PORTAL,
    "portal-quotes": PORTAL,
    "portal-quote": PORTAL,
    "portal-quote-decision": PORTAL,
    "portal-quote-pdf": PORTAL,
    "portal-invoices": PORTAL,
    "portal-invoice-pdf": PORTAL,
    "portal-invoice-pay": PORTAL,
    "portal-payments": PORTAL,
    "portal-receipt": PORTAL,
    "portal-requests": PORTAL,
    "portal-catalog": PORTAL,
    "portal-messages": PORTAL,
}

METHODS = ("get", "post", "put", "patch", "delete")
ROLES = (None, Role.ADMIN, Role.COMMERCIAL, Role.DG)


# ── découverte des routes ────────────────────────────────────────────────────
def _view_class(callback):
    return getattr(callback, "cls", None) or getattr(callback, "view_class", None)


def collect_routes() -> dict[str, tuple[str, type]]:
    """{nom de route: (motif d'URL, classe de vue)} — la route fourre-tout 404 est exclue."""
    routes: dict[str, tuple[str, type]] = {}

    def walk(patterns, prefix=""):
        for pattern in patterns:
            if isinstance(pattern, URLResolver):
                walk(pattern.url_patterns, prefix + str(pattern.pattern))
            elif isinstance(pattern, URLPattern):
                if pattern.name and pattern.name != "api-not-found":
                    routes[pattern.name] = (
                        prefix + str(pattern.pattern),
                        _view_class(pattern.callback),
                    )

    walk(get_resolver().url_patterns)
    # on ne garde que l'API : l'admin Django (/django-admin/) a sa propre sécurité
    return {name: value for name, value in routes.items() if value[0].startswith("api/")}


def implemented_methods(view_cls) -> list[str]:
    return [m for m in METHODS if hasattr(view_cls, m)]


def url_for(name: str) -> str:
    """URL factice : identifiants inventés, jamais résolus en base."""
    some_uuid = uuid.UUID(int=1)
    kwargs = {
        "rate-cards-activate": {"card_id": some_uuid},
        "rate-cards-duplicate": {"card_id": some_uuid},
        "client-assign": {"client_id": some_uuid},
        "client-claim": {"client_id": some_uuid},
        "client-assignments": {"client_id": some_uuid},
        "admin-rate-card-lines": {"card_id": some_uuid},
        "admin-rate-card-line": {"card_id": some_uuid, "line_id": some_uuid},
        "assistant-offers": {"card_id": some_uuid},
        "assistant-offer": {"card_id": some_uuid, "line_id": some_uuid},
        "delegation-detail": {"delegation_id": some_uuid},
        "trash-restore": {"item_id": some_uuid},
        "trash-item": {"item_id": some_uuid},
        "client-portal-access": {"client_id": some_uuid},
        "client-portal-users": {"client_id": some_uuid},
        "client-portal-user": {"client_id": some_uuid, "user_id": some_uuid},
        "client-portal-user-resend": {"client_id": some_uuid, "user_id": some_uuid},
        "client-portal-user-sessions": {"client_id": some_uuid, "user_id": some_uuid},
        "portal-activate": {"token": "jeton-factice"},
        "portal-password-reset": {"token": "jeton-factice"},
        "portal-device": {"device_id": some_uuid},
        "portal-session": {"session_id": some_uuid},
        "visitor-inbox-delete": {"reference": "DEM-2026-0001"},
        "admin-client-active": {"client_id": some_uuid},
        "admin-client-detail": {"client_id": some_uuid},
        "admin-import-rate-lines": {"card_id": some_uuid},
        "admin-format-detail": {"format_id": some_uuid},
        "admin-format-image": {"format_id": some_uuid},
        "public-format-image": {"format_id": some_uuid},
        "rate-card-detail": {"card_id": some_uuid},
        "project-simulations": {"project_id": some_uuid},
        "admin-user-detail": {"user_id": some_uuid},
        "project-detail": {"project_id": some_uuid},
        "project-status": {"project_id": some_uuid},
        "project-submit": {"project_id": some_uuid},
        "project-follow-ups": {"project_id": some_uuid},
        "project-follow-up": {"project_id": some_uuid, "follow_up_id": some_uuid},
        "admin-user-active": {"user_id": some_uuid},
        "public-quote-track": {"token": "jeton-factice"},
        "visitor-inbox-status": {"reference": "DEV-2026-0001"},
        "visitor-inbox-convert": {"reference": "DEM-2026-0001"},
        "visitor-inbox-quote": {"reference": "DEM-2026-0001"},
        "client-detail": {"client_id": some_uuid},
        "client-contacts": {"client_id": some_uuid},
        "client-contact-detail": {"client_id": some_uuid, "contact_id": some_uuid},
        "client-messages": {"client_id": some_uuid},
        "quote-detail": {"quote_id": some_uuid},
        "quote-schedule": {"quote_id": some_uuid},
        "quote-cancel": {"quote_id": some_uuid},
        "ad-break-detail": {"break_id": some_uuid},
        "quote-send": {"quote_id": some_uuid},
        "quote-decision": {"quote_id": some_uuid},
        "quote-pdf": {"quote_id": some_uuid},
        "quote-invoice": {"quote_id": some_uuid},
        "project-quotes": {"project_id": some_uuid},
        "invoice-detail": {"invoice_id": some_uuid},
        "invoice-send": {"invoice_id": some_uuid},
        "invoice-pdf": {"invoice_id": some_uuid},
        "invoice-credit-note": {"invoice_id": some_uuid},
        "invoice-payments": {"invoice_id": some_uuid},
        "payment-receipt": {"payment_id": some_uuid},
        "payment-confirm": {"payment_id": some_uuid},
        "payment-cancel": {"payment_id": some_uuid},
        "portal-quote": {"quote_id": some_uuid},
        "portal-quote-decision": {"quote_id": some_uuid},
        "portal-quote-pdf": {"quote_id": some_uuid},
        "portal-invoice-pdf": {"invoice_id": some_uuid},
        "portal-invoice-pay": {"invoice_id": some_uuid},
        "portal-receipt": {"payment_id": some_uuid},
    }.get(name, {})
    return reverse(name, kwargs=kwargs)


def policy_for(name: str, method: str) -> str:
    policy = POLICY[name]
    return policy if isinstance(policy, str) else policy[method]


# ── cas de test ──────────────────────────────────────────────────────────────
ROUTES = collect_routes()


def _cases():
    for name, (_, view_cls) in sorted(ROUTES.items()):
        if name not in POLICY:
            continue
        for method in implemented_methods(view_cls):
            yield pytest.param(name, method, id=f"{name}-{method.upper()}")


def test_toutes_les_routes_sont_classees():
    """Une route absente de POLICY = un endpoint dont personne n'a décidé les droits."""
    unclassified = sorted(set(ROUTES) - set(POLICY))
    stale = sorted(set(POLICY) - set(ROUTES))
    assert not unclassified, f"Routes sans politique d'accès : {unclassified}"
    assert not stale, f"Politiques pour des routes qui n'existent plus : {stale}"


def test_les_politiques_par_methode_couvrent_toutes_les_methodes():
    """Une politique ``{méthode: …}`` doit nommer chaque méthode réellement implémentée."""
    for name, policy in POLICY.items():
        if isinstance(policy, dict):
            assert set(policy) == set(implemented_methods(ROUTES[name][1])), name


def test_la_matrice_couvre_un_nombre_raisonnable_de_cas():
    assert len(list(_cases())) >= 35


@pytest.fixture
def clients(db):
    return {
        None: client_for(),
        Role.ADMIN: client_for(create_user(Role.ADMIN)),
        Role.COMMERCIAL: client_for(create_user(Role.COMMERCIAL)),
        Role.DG: client_for(create_user(Role.DG)),
    }


@pytest.mark.parametrize(("name", "method"), list(_cases()))
def test_matrice_des_acces(clients, name, method):
    url = url_for(name)
    policy = policy_for(name, method)
    allowed = ALLOWED_ROLES[policy]

    for role in ROLES:
        response = getattr(clients[role], method)(url, {})
        label = f"{method.upper()} {url} en tant que {role or 'anonyme'}"
        if policy == PORTAL:  # une session GTV n'ouvre pas l'espace client
            assert response.status_code == 401, (
                f"{label} devrait donner 401, reçu {response.status_code}"
            )
            assert response.json()["error"]["code"] == "UNAUTHENTICATED"
        elif role in allowed:
            assert response.status_code not in (401, 403), (
                f"{label} devrait être autorisé : {response.status_code}"
            )
        elif role is None:
            assert response.status_code == 401, (
                f"{label} devrait donner 401, reçu {response.status_code}"
            )
            assert response.json()["error"]["code"] == "UNAUTHENTICATED"
        else:
            assert response.status_code == 403, (
                f"{label} devrait donner 403, reçu {response.status_code}"
            )
            assert response.json()["error"]["code"] == "FORBIDDEN"


def test_un_compte_desactive_perd_l_acces_meme_avec_une_session_ouverte():
    """HasRole exige ``is_active`` : une session déjà ouverte ne survit pas à la désactivation."""
    admin = create_user(Role.ADMIN)
    create_user(Role.ADMIN)  # deuxième admin actif : la garde « dernier ADMIN » ne bloque pas
    client = client_for(admin)
    assert client.get("/api/admin/users").status_code == 200
    admin.is_active = False
    admin.save()
    assert client.get("/api/admin/users").status_code in (401, 403)


def test_le_role_est_lu_en_base_a_chaque_requete():
    """Rétrograder un ADMIN en DG prend effet immédiatement, sans reconnexion."""
    admin = create_user(Role.ADMIN)
    create_user(Role.ADMIN)
    client = client_for(admin)
    assert client.get("/api/admin/rate-cards").status_code == 200
    admin.role = Role.DG
    admin.save()
    assert client.get("/api/admin/rate-cards").status_code == 403
