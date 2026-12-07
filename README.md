# GTV Media Sales

Plateforme commerciale interactive de vente d'espaces publicitaires.

- **Backend** : Python 3.14, Django 6.1, Django REST Framework, PostgreSQL (`backend/`)
- **Frontend** : React, Vite, Tailwind (`frontend/`)
- **Authentification** : formulaire de connexion React → session Django (cookie `sessionid`, HttpOnly) + protection CSRF. Plus de JWT.
- **`legacy-express/`** : ancien backend Express, conservé en lecture seule jusqu'à la recette (supprimé ensuite).

## Structure

```
.
├── backend/                 Django + DRF
│   ├── gtvmediasales/       projet : settings/ (base, dev, prod), urls, env.py
│   ├── core/                socle : modèles de base, format de réponse {data}/{error}, camelCase, audit
│   ├── accounts/            utilisateurs, login/logout/me, limiteur de tentatives, gestion des comptes
│   ├── catalog/ pricing/ audience/ scoring/    référentiels, grilles tarifaires, scoring
│   ├── crm/ projects/ assistant/ quotes/ api/  clients, projets, simulations, devis, espace visiteur
│   └── requirements*.in / *.txt                dépendances
├── frontend/                React + Vite (src/pages, components, services/api.ts, store)
├── deploy/nginx.conf        reverse proxy de production
├── docs/SQL_TO_MODELS.md    correspondance SQL → models Django
├── scripts/tasks.py         tâches multiplateformes appelées par le Makefile
├── docker-compose.yml       développement : PostgreSQL + Django + Vite
├── Makefile                 point d'entrée de toutes les commandes (make help)
└── .env.example             modèle des variables d'environnement
```

## Démarrage (développement)

Prérequis : Python 3.14, Node.js 22, PostgreSQL, `make` (`uv` recommandé).

```bash
make setup          # .env, venv, dépendances, DJANGO_SECRET_KEY, base, migrations
# Renseigner DB_PASSWORD dans .env avant make db-create / migrate si nécessaire
make create-user ARGS='--email admin@gtv.ga --name "Admin GTV" --role ADMIN'
make seed           # formats, grille active, audiences, clients de démo (fictifs, idempotent)
make dev            # Django (:8000) + Vite (:5173)
```

Démarrage express en développement : `make seed ARGS="--with-users"` crée aussi trois comptes de démo
(`admin@gtv.ga`, `commercial@gtv.ga`, `dg@gtv.ga`) avec le mot de passe `SEED_PASSWORD`
(défaut de développement affiché par la commande). Refusé hors `DEBUG` sauf `--force`.

Pour remplir le tableau de bord : `make seed ARGS="--with-users --with-sales"` (ou `npm run seed:sales`) crée en plus
un historique de ventes fictif sur 12 mois (projets « (démo) », devis, factures, paiements). DEBUG uniquement :
les factures sont des pièces inaltérables.

E-mails en développement : écrits dans `backend/sent_emails/` (un fichier par envoi, ignoré par git) ;
`EMAIL_DEV_BACKEND=console` les affiche dans le terminal. En DEBUG, le lien de connexion à l'espace client
est aussi journalisé dans le terminal du serveur.

Sans `make` : `npm run dev`, `npm run migrate`, `npm run create-user -- --email … --name … --role ADMIN`
(les scripts racine délèguent au Makefile / à `manage.py`).

Avec Docker : `cp .env.example .env`, renseigner `DB_PASSWORD` et `DJANGO_SECRET_KEY`, puis `docker compose up --build`.

Sans NEW_USER_PASSWORD dans l'environnement, `create_user` génère un mot de passe aléatoire affiché **une seule fois**.

## Commandes utiles

| Commande | Rôle |
|---|---|
| `make help` | liste toutes les cibles |
| `make test` / `make test-backend ARGS="-k login"` | tests (pytest) + typecheck frontend |
| `make test-cov` | couverture (HTML dans `backend/htmlcov`) |
| `make lint` / `make format` | ruff |
| `make migrate` / `make makemigrations` / `make migrate-check` | migrations Django |
| `make check-deploy` | `manage.py check --deploy` avec les réglages de production |
| `make db-backup` / `make db-restore FILE=…` | sauvegarde / restauration SQL |
| `make freeze` | fige `requirements*.txt` depuis les `.in` (uv) |
| `make ci` | pipeline locale complète |

## Variables d'environnement

Un seul jeu de fichiers, à la racine, lu par Django (`backend/gtvmediasales/env.py`) et par Vite (`envDir: '..'`).

| Fichier | Rôle | Commité |
|---|---|---|
| `.env.example` | modèle complet | oui |
| `.env` | valeurs réelles et secrets | non |
| `.env.development` | surcharges du mode développement | oui (sans secret) |
| `.env.production` | surcharges de production (optionnel) | non |

Priorité : variables du système > `.env.<mode>` > `.env`. Seules les variables `VITE_*` sont visibles dans le navigateur.
Variables principales : `DJANGO_SECRET_KEY` (≥ 32 car., obligatoire), `DB_*`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`,
`SESSION_COOKIE_AGE_HOURS` (8 par défaut), `TRUST_PROXY`, `PUBLIC_SITE_URL`, `TRACKING_TOKEN_TTL_DAYS`,
`EXPIRY_REMINDER_DAYS`, `DEFAULT_FROM_EMAIL`.

## Authentification par session

1. Au démarrage, le frontend appelle `GET /api/auth/csrf` : Django pose le cookie `csrftoken`.
2. Le formulaire envoie `POST /api/auth/login` `{ "email", "password" }` (`credentials: 'include'`, en-tête `X-CSRFToken`).
   Django ouvre une session (cookie `sessionid`, HttpOnly, SameSite=Lax, 8 h fixes, stockée en base).
3. `GET /api/auth/me` restaure l'utilisateur après un rafraîchissement de page ; `POST /api/auth/logout` ferme la session (204).
4. Toute requête non sûre (POST, PUT, PATCH, DELETE) doit porter `X-CSRFToken`. Un 401 renvoie vers la page de connexion.

Erreurs au format `{ "error": { "code", "message" } }` : `VALIDATION_ERROR` (400), `INVALID_CREDENTIALS` (401),
`ACCOUNT_DISABLED` (403), `TOO_MANY_ATTEMPTS` (429, en-tête `Retry-After`). 5 échecs par couple IP + e-mail ou 30 par IP bloquent
la connexion 15 minutes. Un mot de passe modifié ou un compte désactivé invalide les sessions existantes (comportement natif de Django).
Les connexions sont journalisées dans `core.AuditLog`. Réponses de succès : `{ "data": … }`, JSON en camelCase.

## Principales routes de l'API

| Domaine | Routes |
|---|---|
| Compte | `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`, `POST /auth/password` (garde la session courante) |
| Catalogue | `GET /formats` ; ADMIN : `GET/POST /admin/formats`, `PATCH /admin/formats/:id` |
| Tarifs | `GET /rate-cards/active`, `GET /rate-cards/:id` (grille d'un projet, même archivée) ; ADMIN : `POST /rate-cards`, lignes, activation |
| Clients | `GET /clients`, `POST /clients` (ADMIN, COMMERCIAL) ; ADMIN : `GET/POST /admin/clients`, `PATCH /admin/clients/:id[/active]` |
| Projets | `GET/POST /projects`, `GET/PATCH /projects/:id` (brouillon), `PATCH …/status`, `POST …/submit` |
| Plan média | `GET/POST /projects/:id/simulations` : prix relus dans la grille, remise plafonnée, totaux recalculés en `Decimal` |
| Relances | `GET/POST /projects/:id/follow-ups`, `PATCH/DELETE …/follow-ups/:id` |
| Administration | `GET/POST /admin/users`, `PATCH /admin/users/:id` (nom, rôle, mot de passe), `PATCH …/active`, `GET /admin/dashboard` |
| Visiteurs | `/public/catalog`, `/public/scoring/batch`, `/public/quote-requests[/:token]`, `/visitor/quote-requests[/:ref/status]`, `POST /visitor/quote-requests/:ref/convert` (fiche client + projet) |
| Fiche entreprise | `GET/PATCH /clients/:id` (coordonnées de facturation, NIF, RCCM) |
| Devis officiels | `GET /quotes`, `GET/PATCH /quotes/:id` (brouillon), `POST …/send`, `POST …/decision`, `GET …/pdf`, `GET/POST /projects/:id/quotes` (nouvelle version) |
| Facturation | `POST /quotes/:id/invoice`, `GET /invoices` (`?unpaid=1`, `?overdue=1`, `status`, `kind`, `clientId`, `q`), `GET /invoices/:id[/pdf]`, `POST …/credit-note` (ADMIN), `POST …/payments` |
| Paiements | `GET /payments`, `GET /payments/:id/receipt` (reçu PDF, montant en lettres), `POST …/cancel` (ADMIN) ; ADMIN : `GET/PUT /admin/billing-settings` |
| Tableau de bord | `GET /dashboard?period=30d|90d|12m|ytd[&ownerId=]` (un commercial ne voit que ses ventes) |
| Messages | `GET /messages/threads`, `GET/POST /clients/:id/messages` (notes internes possibles) |
| Espace client | `POST /portal/login-request`, `POST /portal/login`, `POST /portal/logout`, `GET /portal/me`, `PATCH /portal/company`, `/portal/quotes[/:id[/decision|/pdf]]`, `/portal/invoices[/:id/pdf]`, `/portal/payments[/:id/receipt]`, `/portal/requests`, `/portal/messages` |

### Cycle de vente

Demande visiteur → **Créer le projet** → plan média → soumission → **devis officiel** `DEV-AAAA-NNNN` (TVA, PDF,
versions) → envoi au client (e-mail + espace client) → acceptation / refus (projet gagné / perdu) → **facture**
`FAC-AAAA-NNNN` (numérotation sans trou, inaltérable, coordonnées figées ; correction par **avoir** `AV-`) →
**paiements** partiels ou totaux (statut automatique) → **reçu** `REC-AAAA-NNNN` en PDF.

L'**espace client** (`/espace-client`) est une session distincte des comptes GTV : connexion par lien magique
à usage unique (15 min) envoyé à l'e-mail de facturation ou d'un contact, session de 4 h, données limitées à
l'entreprise du client, actions auditées, limite de 10 demandes de lien par heure.

## Rôles

`ADMIN`, `COMMERCIAL`, `DG` (directeur général : lecture seule sur tout). L'espace `/admin` est réservé à `ADMIN` ; le dernier administrateur actif ne peut être ni désactivé ni supprimé.
Les grilles tarifaires ne sont modifiables qu'en brouillon ; l'activation archive la grille précédente.
L'espace visiteur (`/api/public/*`) fonctionne sans connexion, avec limitation de débit par IP.

## Base de données

PostgreSQL uniquement (contraintes CHECK, index partiels, `DISTINCT ON`). Le schéma est géré par les migrations Django :

```bash
make db-create && make migrate
```

Ancienne base Express à reprendre : voir `docs/SQL_TO_MODELS.md` et la question Q1 de `TACHES_MIGRATION_DJANGO.md` (comptes bcrypt).
Les anciens scripts SQL ne sont plus utilisés (`make legacy-db-apply` seulement pour recréer l'ancienne base).

## Tests

`make test-backend` (pytest + pytest-django, base PostgreSQL de test, `--reuse-db`). Les tests ne tournent pas sur SQLite.
Couverture ≥ 80 % exigée sur `scoring/engine`, `projects/engine` et `accounts` (CI).

## Mise en production

1. Variables : `DJANGO_SETTINGS_MODULE=gtvmediasales.settings.prod`, `DJANGO_SECRET_KEY` neuf, `DB_*` avec un mot de passe fort,
   `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` (`https://votre-domaine`), `TRUST_PROXY=true`, `PUBLIC_SITE_URL`.
   `settings/prod.py` refuse de démarrer si `ALLOWED_HOSTS` ou `CSRF_TRUSTED_ORIGINS` manquent.
2. `make deploy-prep SETTINGS=gtvmediasales.settings.prod` (dépendances prod, build frontend, collectstatic, migrations, check --deploy),
   puis une seule fois `python backend/manage.py createcachetable` (cache du limiteur de connexion, partagé entre workers).
3. Lancer Gunicorn : `cd backend && gunicorn gtvmediasales.wsgi:application --bind 127.0.0.1:8000 --workers 3`.
4. nginx (`deploy/nginx.conf`) sert `frontend/dist` et proxifie `/api` sur le **même domaine** : cookies et CSRF restent simples, pas de CORS.
5. Tâche planifiée quotidienne : `python manage.py send_expiry_reminders` (rappels d'expiration) et `python manage.py clearsessions`.
6. Transport e-mail (question Q7) et accès à `/django-admin` (question Q8) restent à décider.

## Documentation complémentaire

- `docs/SQL_TO_MODELS.md` — correspondance SQL → models, moteurs TypeScript → Python
- `TACHES_MIGRATION_DJANGO.md` — plan de migration et état d'avancement
