<!-- TACHES_MIGRATION_DJANGO.md -->
# GTV Media Sales — Migration du backend Express.js → Django (v2)

> **Objectif** : remplacer entièrement `backend/` (Express + `pg`, migrations `.sql`) par un backend **Django + Django REST Framework + PostgreSQL**. Les fichiers SQL `001` → `010` deviennent des **models Django** et des **migrations Django**.
> **Statut** : ⛔ aucun code n'a été exécuté. Ce fichier est le plan. Cocher chaque case `[x]` au fil de l'avancement.

## Décisions validées (v2)

| Sujet | Décision |
|---|---|
| Langage | **Python 3.14** |
| Framework | **Django 6.1.x** (version stable la plus récente, compatible Python 3.12 → 3.14) |
| API | **Django REST Framework 3.17.x** |
| Base de données | **PostgreSQL** (models Django + sessions en base) |
| Authentification | **Par formulaire de connexion + session Django (cookie)** — **plus de JWT** |
| Bibliothèques | Dernières versions compatibles Python 3.14 : on installe sans pin, on teste, puis on **fige les versions exactes** (tâche A6) |

> ℹ️ Hypothèses prises (à corriger si faux) :
> 1. « models Django » = vos tables SQL deviennent des `models.py`.
> 2. « Authentification par formulaire » = le formulaire de connexion React existant envoie email + mot de passe à l'API, qui ouvre une **session Django** (cookie `sessionid`). Les pages de connexion rendues par Django (templates) ne sont **pas** prévues (voir question Q2).

---

## 0. Constat de l'existant

| Élément | État actuel |
|---|---|
| Routes Express **implémentées** | `GET /api/health`, `POST /api/auth/login`, `GET /api/auth/me` seulement |
| Routes **attendues par le frontend** mais absentes | `/formats`, `/rate-cards*`, `/admin/rate-cards*`, `/scoring/batch`, `/audience/segments*`, `/clients`, `/projects*`, `/admin/users*`, `/public/*`, `/visitor/*` |
| Moteurs métier (TypeScript) | `scoringEngine`, `scoringEngineFull`, `simulationCalculator`, `simulatorEngine` + tests Jest |
| Schéma SQL | 10 fichiers, ~30 tables, index partiels, CHECK, JSONB, trigger `updated_at` |
| Auth actuelle | JWT HS256 + `password_version`, token dans `localStorage` côté frontend |
| Auth cible | Session Django (cookie HttpOnly) + protection CSRF |

⚠️ La migration ne se limite pas à 3 routes : il faut **aussi écrire** les routes que le frontend appelle déjà (parties J, K, L).
⚠️ **Le frontend doit changer** (partie O) : fini le `Authorization: Bearer`, place aux cookies et au jeton CSRF.
🔴 `backend/.env` (avec `JWT_SECRET` réel et `DB_PASSWORD=1234`) est dans l'archive. Voir partie A.

---

## Table de correspondance SQL → Django

| Fichier SQL | Contenu | Devient (app Django → models) |
|---|---|---|
| `001_initial_schema.sql` | format, rate_card, rate_card_line, audience_dataset, client, project, trigger `updated_at` | `catalog.Format`, `pricing.RateCard`, `pricing.RateCardLine`, `audience.AudienceDataset`, `crm.Client`, `projects.Project` |
| `002_users.sql` | user + FK rate_card/project | `accounts.User` (AbstractBaseUser + PermissionsMixin) |
| `003_full_schema.sql` | 24 tables métier | parties C à F |
| `004_public_visitor.sql` | `quote_request.project_id` nullable, `campaign_brief`, `plan_snapshot`, `rate_card_id`, index partiels | champs + `Meta.indexes` sur `quotes.QuoteRequest` / `quotes.TrackingToken` |
| `005_admin_management.sql` | unicité email insensible à la casse, unicité ligne tarifaire sans support | `UniqueConstraint(Lower('email'))`, `UniqueConstraint(condition=Q(support__isnull=True))` |
| `006_admin_clients.sql` | `client.is_active` + index | champ `Client.is_active` |
| `007_revoke_sessions…sql` | `user.password_version` | **supprimé** : Django invalide déjà les sessions quand le mot de passe change ou que le compte est désactivé |
| `008_project_followups.sql` | `project_follow_up` | `projects.ProjectFollowUp` |
| `009_multi_active_rate_cards.sql` | `rate_card.is_default` + unicité + CHECK | champ + `UniqueConstraint` + `CheckConstraint` |
| `010_expiry_reminder.sql` | `tracking_token.reminder_sent_at` | champ `TrackingToken.reminder_sent_at` |

---

## Partie A — Préparation et sécurité

- [x] A1. Créer une branche Git `migration-django` (ne pas travailler sur `main`)
- [ ] A2. **Considérer le `JWT_SECRET` de l'archive comme compromis** et changer le mot de passe PostgreSQL `1234` ⏳ **action humaine** (rotation du secret et du mot de passe PostgreSQL ; ancien `.env` retiré du dépôt mais à considérer comme compromis)
- [x] A3. Retirer `backend/.env` de l'archive/dépôt ; vérifier qu'il est dans `.gitignore`
- [x] A4. Sauvegarder l'ancien backend dans `legacy-express/` (lecture seule, supprimé en partie P)
- [ ] A5. `pg_dump` de la base actuelle si elle contient déjà des données ⏳ **action humaine** (nécessite accès à votre base)
- [ ] A6. Installer **Python 3.14** et créer un environnement virtuel (`python3.14 -m venv .venv`, ou `uv`) ⏳ prêt : `bash scripts/bootstrap_backend.sh` (nécessite le réseau)
- [ ] A7. Installer les dernières versions et **les figer** : ⏳ `requirements.in` / `requirements-dev.in` écrits ; installation/gel via le script ci-dessus
  - [ ] `Django` 6.1.x
  - [ ] `djangorestframework` **3.18.x** (⚠️ la 3.17.2 ne s'importe pas avec Django 6.1.3 : `ImportError: cc_delim_re` ; la 3.18.3 fonctionne, testée)
  - [ ] `psycopg[binary]` (psycopg 3, dernière version compatible Python 3.14)
  - [ ] `python-dotenv` ou `django-environ`
  - [ ] `django-cors-headers` (seulement si le frontend n'est pas servi via le proxy Vite / reverse proxy)
  - [ ] Hasher de mot de passe : **Argon2** (`argon2-cffi`) ou le PBKDF2 natif de Django (Django 6.1 : 1 500 000 itérations) — `bcrypt` n'est gardé que si on migre d'anciens comptes (voir Q1)
  - [ ] Tests : `pytest`, `pytest-django`, `pytest-cov`, `factory_boy`
  - [ ] Qualité : `ruff`
  - [ ] Conversion camelCase : `djangorestframework-camel-case` **si** compatible Python 3.14 / DRF 3.17 ; sinon écrire un renderer/parser maison (petit)
- [ ] A8. Générer `requirements.txt` (versions exactes) et `requirements-dev.txt` ⏳ `requirements*.txt` présents mais avec des **fourchettes** (pas de réseau pour résoudre) : lancer le script pour obtenir les versions exactes
- [ ] A9. Vérifier que `python manage.py check` ne remonte aucun warning de dépréciation Python 3.14 ⏳ dépend de A6/A7 et de `accounts.User` (C1)

---

## Partie B — Squelette du projet Django

- [x] B1. Créer `backend/` neuf : (✅ arborescence créée ; `requirements.txt` produit par A8)
  ```
  backend/                       (mise en page retenue : apps à plat, projet `gtvmediasales`)
  ├── manage.py
  ├── requirements.in / requirements.txt  (+ requirements-dev.in / requirements-dev.txt)
  ├── pytest.ini · ruff.toml · .env.example
  ├── gtvmediasales/             settings/{base,dev,prod}.py · env.py · urls.py · wsgi.py · asgi.py
  ├── core/          setting, audit_log, analytics_event, notification, import_job, erreurs, utilitaires
  ├── accounts/      User, auth par session, rôles, throttling, commande create_user
  ├── catalog/       Format, Support, Program, Slot, FormatSupport
  ├── pricing/       RateCard, RateCardLine, DiscountRule, Coefficient
  ├── audience/      AudienceDataset
  ├── scoring/       ScoringWeightSet + moteurs de scoring
  ├── crm/           Client, Advertiser, Contact
  ├── projects/      Project, ProjectFollowUp, Simulation + moteurs de simulation
  ├── assistant/     AssistantSession, AssistantAnswer, Recommendation
  ├── quotes/        QuoteRequest, Quote, QuoteLine, Appointment, Message, Document, TrackingToken
  └── api/           endpoints visiteurs (/public/*, /visitor/*)
  ```
- [x] B2. `settings/base.py` : `INSTALLED_APPS` (+ `rest_framework`, `django.contrib.postgres`), `AUTH_USER_MODEL = 'accounts.User'`, `DEFAULT_AUTO_FIELD`, `TIME_ZONE`, `USE_TZ = True`
- [x] B3. **PostgreSQL uniquement** (`ENGINE = django.db.backends.postgresql`) ; variables `DB_HOST/PORT/NAME/USER/PASSWORD` reprises de l'actuel `.env.example`
- [x] B4. Chargement de `.env` ; **refuser de démarrer** si `DJANGO_SECRET_KEY` est absent ou trop court (équivalent de l'ancien contrôle `JWT_SECRET`)
- [x] B5. Variables d'environnement : `DJANGO_SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `CORS_ALLOWED_ORIGINS`, `SESSION_COOKIE_AGE_HOURS` (défaut **8**, remplace `JWT_EXPIRES_IN`), `TRUST_PROXY`
- [x] B6. Clés primaires UUID : `default=uuid.uuid4` (plus besoin de l'extension `pgcrypto`)
- [x] B7. Classes abstraites dans `core` : `UUIDModel`, `TimeStampedModel` (`created_at`, `updated_at`), `SoftDeleteModel` (`deleted_at`)
- [x] B8. Pour les `ON DELETE CASCADE` du SQL : utiliser `DB_CASCADE` (nouveauté Django 6.1, suppression gérée par PostgreSQL) **ou** `CASCADE` classique — trancher une fois pour toutes (note : `DB_CASCADE` ne déclenche pas les signaux `pre_delete`/`post_delete`) ✅ tranché : `CASCADE` classique (signaux conservés)
- [x] B9. `.env.example` et `.gitignore` mis à jour (`.venv`, `__pycache__`, `staticfiles`, `.env`)

---

## Partie C — Models : comptes et référentiels (SQL 002, 005, 001)

✅ écrit — ⏳ non exécuté : valider avec `manage.py check` puis `makemigrations` (partie G)

### C1. `accounts.User` (← `002_users`, `005`)  ✅ écrit — ⏳ à valider par `manage.py check` / `makemigrations` (partie G)
- [x] `User(AbstractBaseUser, PermissionsMixin)` : `id` UUID, `email` (150), `name` (100), `role` (`ADMIN`/`COMMERCIAL`/`VIEWER`), `password`, `is_active`, `created_at`
- [x] `UniqueConstraint(Lower('email'))` (unicité insensible à la casse)
- [x] `USERNAME_FIELD = 'email'` ; `UserManager` (normalise `strip().lower()`, `create_user`, `create_superuser`)
- [x] **Pas de colonne `password_version`** : Django invalide les sessions via `get_session_auth_hash()` (changement de mot de passe) et rejette les comptes inactifs à chaque requête
- [x] Propriété `is_staff` dérivée du rôle `ADMIN` (pour l'interface `/django-admin` si activée)

### C2. `catalog` (← `001`, `003`)
- [x] `Format` : code unique, label, category (SPOT/PARRAINAGE/HABILLAGE/AUTRE), duration_sec nullable, is_active, created_at
- [x] `Support` : code unique, label, type (tv/digital/radio), description, is_active
- [x] `Program` : FK support, label, genre, description, target_hint, `broadcast_pattern` (JSONField), `deleted_at`
- [x] `Slot` : FK program (nullable), daypart_code (DAY/ACCESS/PRIME/NIGHT), start_time, end_time, `days` (JSON), `availability` (JSON)
- [x] `FormatSupport` : `UniqueConstraint(format, support)`, FK slot nullable, `eligible`

### C3. `pricing` (← `001`, `003`, `005`, `009`)
- [x] `RateCard` : name, valid_from, valid_to, status (DRAFT/ACTIVE/ARCHIVED), `is_default`, FK created_by, created_at
  - [x] `CheckConstraint` : `valid_to IS NULL OR valid_to > valid_from`
  - [x] `UniqueConstraint(fields=['is_default'], condition=Q(is_default=True))` (une seule grille par défaut)
  - [x] `CheckConstraint` : `NOT is_default OR status='ACTIVE'`
- [x] `RateCardLine` : FK rate_card, FK format, daypart (PRIME/DAY/NUIT/WEEKEND), channel, gross_price (≥ 0), discount_max_pct (0–100), currency (défaut XAF), is_negotiable, FK support nullable, duration_s, condition_note
  - [x] `UniqueConstraint(rate_card, format, support, daypart, duration_s)`
  - [x] `UniqueConstraint(rate_card, format, daypart, channel, condition=Q(support__isnull=True))`
- [x] `DiscountRule` : FK rate_card, type (volume/conditional), threshold_qty, rate_pct (0–100), conditions (JSON), FK approved_by
- [x] `Coefficient` : FK rate_card, type (daypart/seasonality/urgency), key, value (6,3), valid_from, valid_to, `UniqueConstraint(rate_card, type, key, valid_from)`

### C4. `audience` (← `001`)
- [x] `AudienceDataset` : FK format, daypart, channel, period_start, period_end, source, target_segment, grp, reach_pct, affinity_index (nullables), imported_at
  - [x] `CheckConstraint` period_end > period_start
  - [x] `CheckConstraint` reach_pct entre 0 et 100 ou NULL
  - [x] `Index(format, daypart, channel, target_segment, -period_end)`

### C5. `scoring` (← `003`)
- [x] `ScoringWeightSet` : version_label, `weights`, `objective_matrix`, `repetition_targets` (JSON), is_active, FK created_by, created_at
  - [x] `UniqueConstraint(fields=['is_active'], condition=Q(is_active=True))`

---

## Partie D — Models : CRM, projets, simulations (SQL 001, 003, 006, 008)

✅ écrit — ⏳ non exécuté (pas de Django dans l'environnement de rédaction) : valider avec `manage.py check` puis `makemigrations` (partie G)

- [x] D1. `crm.Client` : name, sector, `is_active` (← 006), created_at + `Index(is_active, name)`
- [x] D2. `crm.Advertiser` : company_name, sector_code, city, country (défaut Gabon), size, website, tax_id, created_at, `deleted_at`
- [x] D3. `crm.Contact` : FK advertiser, full_name, function, email, phone, consent_marketing, created_at, `deleted_at`
- [x] D4. `projects.Project` : reference unique (`PRJ-AAAA-NNNN`), title, FK client, FK owner, status (DRAFT/SUBMITTED/NEGOTIATION/CLOSED_WON/CLOSED_LOST), campaign_start/end, budget_target, FK rate_card, `scoring_snapshot` (JSON), created_at, `updated_at` (`auto_now=True`, remplace le trigger `set_updated_at`)
  - [x] `CheckConstraint` campaign_end ≥ campaign_start (si les deux renseignés)
- [x] D5. `projects.ProjectFollowUp` (← 008) : FK project, FK author, note (1–2000 caractères après trim), due_date, completed_at, created_at
  - [x] `Index(due_date, project)` avec `condition=Q(completed_at__isnull=True)`
- [x] D6. `projects.Simulation` : FK project, label, inputs/outputs (JSON), total_ht, total_ttc, grp, cpm, data_flags, FK rate_card, FK weight_set nullable, created_at
- [x] D7. `assistant.AssistantSession` : FK project nullable, session_key unique, status, current_step, FK weight_set, started_at, completed_at, source
- [x] D8. `assistant.AssistantAnswer` : FK session, question_code, value (JSON), answered_at, `UniqueConstraint(session, question_code)`
- [x] D9. `assistant.Recommendation` : FK session, FK format, score, criteria_scores/reasons/flags (JSON), rank, `UniqueConstraint(session, format)`

---

## Partie E — Models : devis, visiteurs, messagerie (SQL 003, 004, 010)

✅ écrit (`quotes/models.py`) — ⏳ non exécuté : valider avec `manage.py check` puis `makemigrations` (partie G)

- [x] E1. `quotes.QuoteRequest` : reference unique, **FK project nullable** (← 004), FK advertiser, FK contact, objective, message, attachments, `campaign_brief`, `plan_snapshot` (JSON), FK rate_card nullable, status (12 valeurs : BROUILLON … CLOS), FK assigned_to, submitted_at, first_reply_at, sla_due_at, `deleted_at`
  - [x] `Index(status, -submitted_at)` avec `condition=Q(deleted_at__isnull=True)`
- [x] E2. `quotes.Quote` : FK quote_request, version, total_ht, tva_rate, total_ttc, conditions, validity_days (30), status, FK approved_by, sent_at, client_decision_at, decision_reason, `UniqueConstraint(quote_request, version)`
- [x] E3. `quotes.QuoteLine` : FK quote, label, FK format nullable, quantity (> 0), unit_price_ht, discount_pct, total_ht, sort_order
- [x] E4. `quotes.Appointment` : FK quote_request nullable, FK contact, type, slot_start/end (+ `CheckConstraint` fin > début), status, FK assigned_to, notes, `ics_uid` unique
- [x] E5. `quotes.Message` : FK quote_request, author_type (PROSPECT/SALES/SYSTEM), author_id, body, attachments, is_internal, created_at, read_at
- [x] E6. `quotes.Document` : owner_type, owner_id, kind, file_path, mime, size_bytes, version, sha256, FK created_by, created_at ✅ tranché : colonnes à plat (comme le SQL, sans dépendance à `contenttypes`)
- [x] E7. `quotes.TrackingToken` : token_hash (SHA-256 unique), subject_type, subject_id, expires_at, revoked_at, last_used_at, use_count, `reminder_sent_at` (← 010)
  - [x] `Index(subject_type, subject_id, expires_at)` avec `condition=Q(revoked_at__isnull=True)`

> Note : le « token » de suivi visiteur (`TrackingToken`) est **conservé** : c'est un lien de suivi public, indépendant de l'authentification du personnel.

---

## Partie F — Models : transverses (SQL 003)

✅ écrit (`core/models.py`) — ⏳ non exécuté : valider avec `manage.py check` puis `makemigrations` (partie G)

- [x] F1. `core.Setting` : `key` (PK texte), value (JSON), label, FK updated_by, updated_at
- [x] F2. `core.AuditLog` : FK user nullable, action, entity, entity_id, before/after (JSON), ip (`GenericIPAddressField`), user_agent, occurred_at + 3 index
- [x] F3. `core.AnalyticsEvent` : session_key, event_type, entity_type, entity_id, payload, page, referrer, device, occurred_at + 2 index
- [x] F4. `core.Notification` : channel, template_code, recipient, payload, status, sent_at, error, created_at
- [x] F5. `core.ImportJob` : kind, file_path, status (6 valeurs), rows_total/ok/error, error_report, FK uploaded_by, FK validated_by, activated_at, created_at
- [x] F6. Rendre `AuditLog` **inaltérable** (`save()` refusé hors création via `_state.adding`, `update()`/`delete()` bloqués sur le queryset)
- [x] F7. Migration de données : les 6 valeurs initiales de `setting` (`tva_rate`, `currency`, `basket_ttl_anon`, `basket_ttl_auth`, `forbidden_sectors`, `demo_mode`) ✅ activée : `core/migrations/0002_seed_settings.py`

---

## Partie G — Migrations Django et base de données PostgreSQL

- [x] G1. `makemigrations` par app ; vérifier l'absence de dépendance circulaire (accounts ← pricing ← projects ← quotes) ✅ `makemigrations --check` : aucun changement en attente
- [ ] G2. Relire chaque migration : `CheckConstraint` et `UniqueConstraint(condition=…)` bien créés
- [x] G3. `migrate` sur base vide : OK de bout en bout ✅ (y compris `core.0001`/`0002` et `accounts.0003`, restés non appliqués sur la base de dev)
- [ ] G4. Table des sessions : `django.contrib.sessions` avec `SESSION_ENGINE = 'django.contrib.sessions.backends.db'` (stockées dans PostgreSQL)
- [ ] G5. Base existante avec données ? Choisir : (a) repartir de zéro + script d'import, (b) `inspectdb` + `migrate --fake-initial` avec `db_table` alignés (voir Q1)
- [ ] G6. Comparer le schéma final avec les anciens `.sql` (diff de `pg_dump --schema-only`)
- [ ] G7. Archiver les anciens `.sql` dans `legacy-express/db/`
- [x] G8. Seed de dev : 1 format par catégorie, 1 support, 1 grille ACTIVE par défaut avec lignes, 1 jeu d'audience, 1 `ScoringWeightSet` actif ✅ `make seed` (`core/management/commands/seed_demo.py`, idempotent, `--with-users` pour les comptes de démo)
- [ ] G9. Planifier `python manage.py clearsessions` (purge des sessions expirées)

---

## Partie H — Socle API (DRF) : format de réponse et erreurs

Le frontend attend : succès `{ "data": … }` ; erreur `{ "error": { "code", "message" } }` ; statut `206` toléré pour le mode dégradé.

- [x] H1. Classe `AppError(status, code, message, headers)`
- [x] H2. `EXCEPTION_HANDLER` DRF personnalisé → toujours `{error:{code,message}}`. Codes : `VALIDATION_ERROR` (400), `UNAUTHENTICATED` (401), `FORBIDDEN` (403), `CSRF_FAILED` (403), `NOT_FOUND` (404), `INVALID_JSON` (400), `TOO_MANY_ATTEMPTS` (429), `INTERNAL_ERROR` (500)
- [x] H3. Renderer qui enveloppe automatiquement dans `{ "data": … }`
- [x] H4. Conversion **snake_case ↔ camelCase** (entrée et sortie)
- [x] H5. Taille max du corps de requête 100 ko (`DATA_UPLOAD_MAX_MEMORY_SIZE`)
- [x] H6. Route inconnue sous `/api/` → 404 JSON au même format
- [x] H7. `Cache-Control: no-store` sur `/api/auth/*`
- [x] H8. `GET /api/health` : `{status:'ok', database:'up'}` ou 503 `{status:'degraded', database:'down'}`
- [x] H9. `REST_FRAMEWORK` : `DEFAULT_AUTHENTICATION_CLASSES = [SessionAuthentication]`, `DEFAULT_PERMISSION_CLASSES = [IsAuthenticated]` (les routes publiques déclarent `AllowAny` explicitement)
- [x] H10. Permissions par rôle : `HasRole('ADMIN', …)`
- [x] H11. Pagination : garder des listes complètes (comme le frontend actuel) ou paginer — trancher ✅ tranché : listes complètes, sans pagination (`DEFAULT_PAGINATION_CLASS = None`)

---

## Partie I — Authentification par formulaire et session

Remplace `authService.ts`, `auth.routes.ts`, `authenticate.ts`, `attemptLimiter.ts`. **Aucun JWT.**

### I1. Endpoints
- [x] `GET /api/auth/csrf` : pose le cookie `csrftoken` (`ensure_csrf_cookie`), appelé au démarrage du frontend
- [x] `POST /api/auth/login` `{ email, password }` : validation (email 3–150 car. avec `@`, mot de passe 1–128 car.), `authenticate()` puis `login()` (Django régénère la clé de session), réponse `{data:{user:{id,email,name,role}}}`
- [x] `POST /api/auth/logout` : `logout()` (la session est détruite côté serveur), 204
- [x] `GET /api/auth/me` : utilisateur de la session courante, sinon 401 `UNAUTHENTICATED`

### I2. Sécurité des sessions et du CSRF
- [x] `SESSION_COOKIE_AGE` = 8 h (variable `SESSION_COOKIE_AGE_HOURS`) ; `SESSION_COOKIE_HTTPONLY = True`, `SESSION_COOKIE_SAMESITE = 'Lax'`, `SESSION_COOKIE_SECURE = True` en production
- [x] `CsrfViewMiddleware` actif : le frontend envoie l'en-tête `X-CSRFToken` sur tout POST/PATCH/PUT/DELETE
- [x] `CSRF_TRUSTED_ORIGINS` renseigné pour le domaine du frontend
- [x] Session **non** renouvelée à chaque requête (`SESSION_SAVE_EVERY_REQUEST = False`) sauf décision contraire (voir Q4)
- [x] Révocation : désactiver un compte ou changer son mot de passe invalide les sessions existantes (comportement natif Django) — à **tester** (partie N)
- [x] Après changement de mot de passe par l'utilisateur lui-même : `update_session_auth_hash` pour ne pas le déconnecter ✅ `POST /api/auth/password` (+ réinitialisation par un ADMIN : `PATCH /api/admin/users/:id`)

### I3. Comportement conservé de l'ancien login
- [x] Comparaison **à temps constant** : si l'email n'existe pas, hacher un mot de passe factice (anti-énumération)
- [x] Même message `INVALID_CREDENTIALS` (401) pour email inconnu et mot de passe faux
- [x] Compte inactif : 403 `ACCOUNT_DISABLED` vérifié **après** le mot de passe (ne pas révéler l'état du compte à un tiers)
- [x] Limiteur de tentatives : 5 échecs par couple IP+email, 30 par IP, fenêtre 15 min, en-tête `Retry-After`, 429 `TOO_MANY_ATTEMPTS` — via le cache Django (LocMem en dev, **cache en base** en prod : ⚠️ lancer une fois `python manage.py createcachetable`)
- [x] `AuditLog` : `LOGIN_SUCCESS`, `LOGIN_FAILED`, `LOGIN_DENIED_INACTIVE` (+ `LOGOUT`) ; un échec d'audit ne bloque jamais la connexion
- [x] IP client fiable derrière proxy (`TRUST_PROXY` → `X-Forwarded-For` / `SECURE_PROXY_SSL_HEADER`)

### I4. Gestion des comptes
- [x] Commande `python manage.py create_user --email … --name … --role ADMIN` (mot de passe via `NEW_USER_PASSWORD` ou généré aléatoirement et affiché une seule fois, 10–128 car.)
- [x] Validateurs de mot de passe Django activés (`AUTH_PASSWORD_VALIDATORS`)
- [x] Interdire de désactiver ou de supprimer le **dernier ADMIN actif**

---

## Partie J — Routes catalogue, tarifs, audience, scoring

- [x] J1. `GET /formats`
- [x] J2. `GET /rate-cards/active` (grille par défaut + lignes)
- [x] J3. `GET /admin/rate-cards` (ADMIN)
- [x] J4. `POST /rate-cards` (création en DRAFT)
- [x] J5. `POST /admin/rate-cards/:id/lines`, `PATCH …/lines/:lineId`, `DELETE …/lines/:lineId` — **modifiables uniquement en DRAFT**
- [x] J6. `PATCH /rate-cards/:id/activate` : archive la grille précédente, gère `is_default`, en **transaction atomique**
- [x] J7. `GET /audience/segments?formatId&daypart&channel`
- [x] J8. `GET /audience/segments/all?rateCardId`
- [x] J9. `POST /scoring/batch` (statut `206` en mode dégradé) ✅ tant que le CPM de référence est NaN (M1), l'efficacité manque : la réponse est donc toujours 206
- [x] J10. `AuditLog` pour chaque action admin sensible (ex. `RATE_CARD_ACTIVATED`)

---

## Partie K — Routes clients, projets, administration

- [x] K1. `GET /clients` (clients actifs)
- [x] K2. `GET /projects`, `GET /projects/:id` (filtrage par propriétaire selon le rôle)
- [x] K3. `POST /projects` (référence `PRJ-AAAA-NNNN` sans collision en concurrence)
- [x] K4. `PATCH /projects/:id/status` (matrice de transitions autorisées)
- [x] K5. `POST /projects/:id/submit` : fige `scoring_snapshot`, statut `SUBMITTED`
- [x] K6. CRUD `ProjectFollowUp` (note, échéance, complétion)
- [x] K7. `GET /admin/users`, `POST /admin/users`, `PATCH /admin/users/:id/active` (ADMIN ; mot de passe jamais renvoyé)
- [x] K8. Tableau de bord admin : indicateurs (grilles, comptes, projets, demandes visiteurs)
- [x] K9. Gestion admin des clients (activer/désactiver)
- [x] K10. Gestion admin des projets et des demandes visiteurs (listes + filtres)

---

## Partie L — Espace visiteur public (sans connexion)

- [x] L1. `GET /public/catalog` (`AllowAny`)
- [x] L2. `POST /public/scoring/batch`
- [x] L3. `POST /public/quote-requests` : crée `Advertiser` + `Contact` + `QuoteRequest` (sans projet), `plan_snapshot`, `campaign_brief`, jeton de suivi → `{reference, trackingToken}`
  - [x] Jeton aléatoire ≥ 128 bits (`secrets.token_urlsafe`), **stocké haché SHA-256**, jamais en clair
  - [x] Limitation de débit anti-spam (throttle DRF par IP)
  - [x] Validation stricte (e-mail, longueurs, quantités > 0, secteurs interdits via `Setting`)
  - [x] Vérifier le comportement CSRF pour un visiteur **anonyme** (DRF n'applique le CSRF qu'aux requêtes authentifiées par session) et le documenter
- [x] L4. `GET /public/quote-requests/:token` (non expiré, non révoqué ; incrémente `use_count`, `last_used_at`)
- [x] L5. `GET /visitor/quote-requests` (boîte de réception interne, authentifiée)
- [x] L6. `PATCH /visitor/quote-requests/:reference/status`
- [x] L7. Commande `python manage.py send_expiry_reminders` (rappel 3 jours avant expiration, renseigne `reminder_sent_at`)
- [x] L8. Envoi via la table `Notification` ; transport e-mail (console en dev, SMTP en prod)

---

## Partie M — Moteurs métier (port TypeScript → Python 3.14)

> Ports **fidèles** : mêmes entrées, mêmes sorties, mêmes arrondis. Les tests Jest existants servent de spécification.

- [x] M1. `scoringEngine.ts` → `apps/scoring/engine/scoring_engine.py` (redistribution des poids, modes COMPLET / DÉGRADÉ_PARTIEL / DÉGRADÉ_TOTAL / INDISPONIBLE)
- [x] M2. `scoringEngineFull.ts` → `scoring_engine_full.py` (`apply_elimination_filters`, `score_campaign_option_full`, `recommend`) ✅ `scoring/engine/scoring_engine_full.py`
- [x] M3. `simulationCalculator.ts` → `apps/projects/engine/simulation_calculator.py` ✅ `projects/engine/simulation_calculator.py` (centimes entiers + `Decimal`)
- [x] M4. `simulatorEngine.ts` → `simulator_engine.py` (trancher : reste-t-il uniquement côté frontend ? voir Q3) ✅ `projects/engine/simulator_engine.py` — **Q3 tranchée** : l'interactif reste côté frontend, le port Python sert de référence serveur
- [x] M5. `decimal.Decimal` pour tous les montants (jamais de `float`), attention aux différences d'arrondi avec JavaScript ✅ `Decimal` partout pour l'argent ; `float` uniquement pour les scores/ratios ; arrondi JS via `core.numeric.js_round`
- [x] M6. Annotations de type modernes Python 3.14 (dataclasses, `TypedDict`) ; `mypy` ou `pyright` optionnel ✅ dataclasses + `Literal` (mypy/pyright non imposé)
- [x] M7. Brancher les moteurs sur les models (audience la plus récente via l'index dédié)
- [x] M8. Poids lus depuis le `ScoringWeightSet` actif — **jamais codés en dur**

---

## Partie N — Tests (Jest → pytest)

- [x] N1. `pytest.ini` + `conftest.py` (base de test PostgreSQL, fixtures utilisateur ADMIN/COMMERCIAL/VIEWER, client API avec session et CSRF) ✅ `pytest.ini` + `conftest.py` (PostgreSQL, fixtures ADMIN/COMMERCIAL/VIEWER, `api_csrf`)
- [x] N2. `scoringEngine.test.ts` → `test_scoring_engine.py`
- [x] N3. `scoringEngineFull.test.ts` → `test_scoring_engine_full.py` ✅ `scoring/tests/test_scoring_engine_full.py`
- [x] N4. `simulationCalculator.test.ts` → `test_simulation_calculator.py` ✅ `projects/tests/test_simulation_calculator.py` (100 %)
- [x] N5. `simulatorEngine.test.ts` → `test_simulator_engine.py` (si porté) ✅ `projects/tests/test_simulator_engine.py` (porté)
- [x] N6. `attemptLimiter.test.ts` → `test_login_throttle.py` ✅ `accounts/tests/test_login_throttle.py`
- [x] N7. `authService.test.ts` → `test_auth_session.py` ✅ `accounts/tests/test_auth_session.py` : login OK, mauvais mot de passe, compte désactivé, anti-énumération, `/me` sans session (401), logout, **POST sans en-tête CSRF refusé (403)**, session invalidée après désactivation du compte, session invalidée après changement de mot de passe, audit
- [x] N8. Contraintes de base : une seule grille par défaut, une seule `ScoringWeightSet` active, email unique insensible à la casse, CHECK des dates ✅ `core/tests/test_db_constraints.py`
- [x] N9. Permissions par rôle sur chaque route admin ✅ `core/tests/test_permissions_matrix.py`
- [x] N10. Format de réponse (`{data}` / `{error}`) et camelCase ✅ `core/tests/test_response_format.py`
- [x] N11. Couverture minimale à fixer (ex. ≥ 80 % sur `engine/` et `accounts/`) ✅ seuil ≥ 80 % : **98 %** mesuré sur `engine/` + `accounts/` (478 tests passés)

---

## Partie O — Frontend (changements imposés par l'authentification par session)

- [x] O1. `vite.config.ts` : proxy `/api` → `http://localhost:8000` (même origine = cookies et CSRF simples)
- [x] O2. `services/api.ts` :
  - [x] supprimer la lecture de `localStorage.getItem('gtv_token')` et l'en-tête `Authorization: Bearer`
  - [x] ajouter `credentials: 'include'`
  - [x] lire le cookie `csrftoken` et l'envoyer dans `X-CSRFToken` pour les méthodes non sûres
  - [x] appeler `GET /auth/csrf` au démarrage de l'application
  - [x] sur 401 : vider l'état utilisateur et rediriger vers la page de connexion
  - [x] gérer les réponses **204** (corps vide, ex. logout, suppression) : ne pas appeler `res.json()` dessus
  - [x] les paramètres d'URL restent en camelCase (`?formatId=…`) : seul le corps JSON est converti
- [x] O3. `store/authStore.ts` : plus de token stocké ; l'utilisateur vient de `/auth/me` (rechargé au démarrage pour restaurer la session après un rafraîchissement de page)
- [x] O4. `types/auth.ts` : retirer `token` du type de réponse de login
- [x] O5. `pages/LoginPage.tsx` : formulaire → `POST /auth/login` ; gestion des erreurs `INVALID_CREDENTIALS`, `ACCOUNT_DISABLED`, `TOO_MANY_ATTEMPTS`
- [x] O6. Bouton de déconnexion → `POST /auth/logout`
- [x] O7. Nettoyer le `localStorage` de l'ancienne clé `gtv_token` (migration silencieuse)
- [x] O8. Vérifier chaque appel de `api.ts` contre le nouveau backend (champs, statuts, codes d'erreur) ✅ routes confrontées aux `urls.py` ; ✅ `hooks/useScoring.ts` (ancienne route `/api/scoring`, inutilisé) supprimé ; ⏳ typage/exécution (`npm install`, `tsc`, `vite`) à lancer avec le réseau

---

## Partie P — Racine du dépôt, documentation et mise en production

- [x] P1. `package.json` racine : ne gère plus que `frontend` (workspace `backend` retiré) ⏳ relancer `npm install` pour régénérer `package-lock.json`
- [x] P2. Scripts racine (ou `Makefile`) : `dev:backend` (`python manage.py runserver`), `dev:frontend`, `test`, `migrate`, `create-user` ✅ `package.json` racine + `Makefile` (cible `create-user`) + `scripts/tasks.py` (qui manquait à l'archive)
- [x] P3. `docker-compose.yml` (optionnel) : PostgreSQL + Django + Vite ✅ + `backend/Dockerfile`, `frontend/Dockerfile` ⏳ non exécuté (pas de Docker ici)
- [x] P4. `.gitignore` racine mis à jour ✅ (+ `.dockerignore`)
- [x] P5. CI (optionnel) : `ruff`, `pytest`, `python manage.py check --deploy` ✅ `.github/workflows/ci.yml` + `backend/pyproject.toml` (config ruff) ⏳ à valider au premier run ; `ruff` peut signaler des corrections de style sur le code existant
- [x] P6. Réécrire `README.md` ✅ : structure, démarrage (venv Python 3.14, `pip install -r`, `migrate`, `create_user`, `runserver`), variables d'environnement, tests, fonctionnement de l'authentification par session
- [x] P7. Documenter la table SQL → models ✅ `docs/SQL_TO_MODELS.md`
- [ ] P8. Contrat d'API : OpenAPI via `drf-spectacular` (optionnel mais recommandé, vérifier sa compatibilité Python 3.14) ⏳ non fait : compatibilité Python 3.14 / DRF 3.18 à vérifier avec le réseau, et les rendus `{data}` + camelCase demanderont un hook de post-traitement
- [x] P9. `settings/prod.py` ✅ (+ `deploy/nginx.conf`, refus de démarrer sans `ALLOWED_HOSTS` / `CSRF_TRUSTED_ORIGINS`, `gunicorn` ajouté aux dépendances) ⏳ `make check-deploy` à lancer : `DEBUG=False`, `SECURE_SSL_REDIRECT`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, HSTS, `ALLOWED_HOSTS`, Gunicorn derrière un reverse proxy servant frontend et `/api` sur le **même domaine**
- [ ] P10. Recette complète : parcours visiteur → demande de devis → suivi par jeton → traitement interne → grille tarifaire → activation → déconnexion / expiration de session
- [ ] P11. Supprimer `legacy-express/` une fois la recette validée
- [ ] P12. Fusionner `migration-django` dans `main`

---

## Partie Q — Audit et compléments (après migration)

- [x] Q-1. Formats administrables : `GET/POST /api/admin/formats`, `PATCH /api/admin/formats/:id` + onglet « Formats »
- [x] Q-2. Clients : création par un commercial depuis « Nouveau projet » (`POST /api/clients`), modification admin (`PATCH /api/admin/clients/:id`) + onglet « Clients »
- [x] Q-3. Projet en brouillon modifiable (`PATCH /api/projects/:id`)
- [x] Q-4. Plan média enregistré côté serveur (`GET/POST /api/projects/:id/simulations`, modèle `Simulation`) : plus de perte au rafraîchissement ; prix relus dans la grille, remise plafonnée
- [x] Q-5. L'espace de travail utilise la grille DU projet (`GET /api/rate-cards/:id`), plus la grille active
- [x] Q-6. Relances branchées dans l'espace de travail ; modification de compte (nom, rôle, mot de passe) en administration
- [x] Q-7. Simulateur : suppression de ligne, pas de doublon, quantités entières, remise bornée, avertissement de modifications non enregistrées
- [x] Q-8. `ruff` propre sur tout le backend (imports triés) ; recette HTTP de bout en bout (36 vérifications)

## Partie R — Cycle de vente complet, espace client, tableau de bord

- [x] R-1. Fiche entreprise unique : champs de facturation sur `Client` (raison sociale, NIF, RCCM, adresse…), `Advertiser.client` ; page `/clients/:id`
- [x] R-2. Conversion d'une demande visiteur en client + projet (plan repris en simulation)
- [x] R-3. Devis officiels numérotés `DEV-` : TVA, validité, conditions, PDF, versions, expiration automatique ; pages `/devis`, `/devis/:id`, panneau dans le projet
- [x] R-4. Décision du client (GTV ou espace client) → projet gagné / perdu
- [x] R-5. App `billing` : factures `FAC-` inaltérables (snapshots), avoirs `AV-`, paiements partiels, reçus `REC-` avec montant en lettres, annulation de paiement ; pages `/factures`, `/factures/:id`
- [x] R-6. Notifications e-mail avec PDF joint (devis, facture, avoir, reçu, messages, décision)
- [x] R-7. Impayés : filtres « à encaisser » / « en retard », ancienneté des créances
- [x] R-8. App `portal` : espace client (lien magique, session séparée, isolation par entreprise, audit, limitation) ; pages `/espace-client*`
- [x] R-9. Messagerie GTV ↔ client, notes internes ; page `/messages`
- [x] R-10. Tableau de bord `/tableau-de-bord` : KPI, évolution 12 mois, créances, top clients, formats, chaînes, tranches, modes de paiement, entonnoir, performance par commercial, à faire
- [x] R-11. Paramètres de facturation (onglet admin « Facturation ») ; `seed_demo --with-sales` ; reportlab ajouté aux dépendances
- [ ] R-12. À valider par GTV : taux de TVA légal, mentions obligatoires des factures, coordonnées bancaires, envoi d'e-mails réel (SMTP) en production

## Ordre d'exécution recommandé

1. **A → B** : préparation, Python 3.14, squelette
2. **C → F** : models, puis **G** : migrations PostgreSQL
3. **H → I** : socle API + connexion par session → *première démo : login/logout avec le frontend adapté (partie O)*
4. **M → N** (moteurs + tests) en parallèle de **J**
5. **J → L** : routes métier
6. **O (fin) → P** : intégration, docs, recette

---

## Questions à trancher avant de coder

- [ ] Q1. Base **existante avec des comptes à conserver** ? Si oui, il faut garder `bcrypt` pour lire les anciens hash (sinon on repart avec Argon2/PBKDF2 et les utilisateurs sont recréés)
- [ ] Q2. « Formulaire » = **formulaire React** (hypothèse retenue) ou pages de connexion **rendues par Django** (templates) ?
- [ ] Q3. Le moteur `simulatorEngine` reste-t-il uniquement côté frontend ?
- [x] Q4. Durée de session : 8 h fixes, ou prolongée à chaque activité (`SESSION_SAVE_EVERY_REQUEST`) ? ✅ retenu par défaut : 8 h fixes (modifiable)
- [ ] Q5. Frontend et API servis sur le **même domaine** en production ? (recommandé : simplifie cookies et CSRF ; sinon CORS + `SameSite=None; Secure` à prévoir)
- [x] Q6. Cache pour le limiteur de tentatives en production : Redis disponible, ou cache en base ? ✅ retenu par défaut : cache en base (`createcachetable`), à changer si Redis est disponible
- [ ] Q7. Transport e-mail pour les notifications et rappels d'expiration ?
- [ ] Q8. Activer l'interface `/django-admin` pour les référentiels, ou uniquement l'espace admin React ?
