# =============================================================================
# GTV Media Sales — Makefile (portable Windows / Linux / macOS)
#   Backend  : Django 6 + DRF + PostgreSQL        (backend/)
#   Frontend : React + Vite + Tailwind (workspace) (frontend/)
#   Legacy   : ancien backend Express (supprimé après recette, P11) (legacy-express/)
#
# Aucune syntaxe shell : fonctionne avec cmd.exe, PowerShell et bash.
# Les tâches complexes sont dans scripts/tasks.py.
# Usage : make help
# =============================================================================

.DEFAULT_GOAL := help

# --- Variables ---------------------------------------------------------------
BACKEND_DIR    := backend
FRONTEND_DIR   := frontend
LEGACY_DIR     := legacy-express
VENV           := $(BACKEND_DIR)/.venv

ifeq ($(OS),Windows_NT)
  VENV_PY := $(VENV)/Scripts/python.exe
  SYSPY   := python
else
  VENV_PY := $(VENV)/bin/python
  SYSPY   := python3
endif

# Python utilisé pour Django : backend/.venv s'il existe, sinon le python actif
# (ex. environnement conda/venv déjà activé). Forçable : make serve PY=python
PY ?= $(if $(wildcard $(VENV_PY)),$(VENV_PY),python)

TASKS    := $(SYSPY) scripts/tasks.py

# Réglages Django (dev par défaut ; make X SETTINGS=gtvmediasales.settings.prod)
SETTINGS ?= gtvmediasales.settings.dev
HOST     ?= 127.0.0.1
PORT     ?= 8000
MANAGE   := $(PY) $(BACKEND_DIR)/manage.py
DJ       := --settings=$(SETTINGS)

# Arguments libres : make test ARGS="-k login", make migrate APP=quotes ...
ARGS  ?=
APP   ?=
NAME  ?=
FILE  ?=
EMAIL ?=

.PHONY: help
help: ## Affiche cette aide
	 @$(TASKS) help

# =============================================================================
##@ Installation & configuration
# =============================================================================

.PHONY: setup
setup: env install secret-key db-create migrate ## Installation complète (env, dépendances, clé, base, migrations)
	 @echo Projet pret. Lancez : make dev

.PHONY: install
install: install-backend install-frontend ## Installe backend + frontend

.PHONY: venv
venv: ## Crée le venv Python backend/.venv (uv, sinon python -m venv)
	 @$(TASKS) venv

.PHONY: install-backend
install-backend: ## Installe les dépendances Python (dev incluses)
	 @$(TASKS) install-backend

.PHONY: install-backend-prod
install-backend-prod: ## Installe uniquement les dépendances de production
	 @$(TASKS) install-backend-prod

.PHONY: install-frontend
install-frontend: ## Installe les dépendances npm (workspaces, depuis la racine)
	 npm install

.PHONY: install-legacy
install-legacy: ## Installe les dépendances de l'ancien backend Express
	 npm --prefix $(LEGACY_DIR) install

.PHONY: freeze
freeze: ## Recompile requirements.txt et requirements-dev.txt depuis les .in (uv)
	 @$(TASKS) freeze

.PHONY: upgrade-deps
upgrade-deps: ## Met à jour les dépendances Python (recompile avec --upgrade)
	 @$(TASKS) upgrade-deps

.PHONY: outdated-frontend
outdated-frontend: ## Liste les paquets npm obsolètes
	 -npm outdated --workspaces --include-workspace-root

.PHONY: env
env: ## Crée .env (racine, partagé backend + frontend) depuis .env.example (sans écraser)
	 @$(TASKS) env

.PHONY: secret-key
secret-key: ## Génère DJANGO_SECRET_KEY dans .env (racine) si elle est vide
	 @$(TASKS) secret-key

.PHONY: print-secret
print-secret: ## Affiche une clé secrète aléatoire (sans l'écrire)
	 @$(TASKS) print-secret

# =============================================================================
##@ Développement
# =============================================================================

.PHONY: dev
dev: ## Lance Django + Vite en parallèle
	 @$(MAKE) -j2 --no-print-directory serve vite

.PHONY: serve
serve: ## Serveur Django (HOST:PORT, défaut 127.0.0.1:8000)
	 $(MANAGE) runserver $(HOST):$(PORT) $(DJ)

.PHONY: vite
vite: ## Serveur Vite (http://localhost:5173)
	 npm run dev:frontend

.PHONY: preview
preview: ## Prévisualise le build du frontend
	 npm run preview -w $(FRONTEND_DIR)

.PHONY: legacy-dev
legacy-dev: ## Ancien backend Express en watch (port 3000)
	 npm --prefix $(LEGACY_DIR) run dev

.PHONY: shell
shell: ## Shell Django
	 $(MANAGE) shell $(DJ)

.PHONY: dbshell
dbshell: ## Console psql via Django
	 $(MANAGE) dbshell $(DJ)

# =============================================================================
##@ Base de données (PostgreSQL & migrations Django)
# =============================================================================

.PHONY: db-create
db-create: ## Crée la base PostgreSQL (DB_NAME de .env à la racine) si absente
	 @$(TASKS) db-create

.PHONY: db-drop
db-drop: ## Supprime la base (confirmation demandée)
	 @$(TASKS) db-drop

.PHONY: db-reset
db-reset: db-drop db-create migrate ## Recrée la base puis applique les migrations

.PHONY: db-backup
db-backup: ## Sauvegarde SQL vers backups/<DB_NAME>_<date>.sql
	 @$(TASKS) db-backup

.PHONY: db-restore
db-restore: ## Restaure un dump : make db-restore FILE=backups/xxx.sql
	 @$(TASKS) db-restore $(FILE)

.PHONY: legacy-db-apply
legacy-db-apply: ## Applique les anciennes migrations SQL 001→010 (legacy-express/db)
	 @$(TASKS) legacy-db-apply

.PHONY: makemigrations
makemigrations: ## Génère les migrations (APP=quotes NAME=ma_migration optionnels)
	 $(MANAGE) makemigrations $(APP) $(if $(NAME),--name $(NAME),) $(DJ)

.PHONY: migrations
migrations: makemigrations ## Alias de makemigrations (APP=quotes NAME=ma_migration optionnels)

.PHONY: migrate
migrate: ## Applique les migrations (APP=quotes optionnel)
	 $(MANAGE) migrate $(APP) $(DJ)

.PHONY: showmigrations
showmigrations: ## Liste l'état des migrations
	 $(MANAGE) showmigrations $(APP) $(DJ)

.PHONY: sqlmigrate
sqlmigrate: ## SQL d'une migration : make sqlmigrate APP=quotes NAME=0001
	 $(MANAGE) sqlmigrate $(APP) $(NAME) $(DJ)

.PHONY: migrate-check
migrate-check: ## Échoue si des modèles n'ont pas de migration (utile en CI)
	 $(MANAGE) makemigrations --check --dry-run $(DJ)

.PHONY: rollback
rollback: ## Annule les migrations d'une app : make rollback APP=quotes [NAME=0003]
	 $(MANAGE) migrate $(APP) $(or $(NAME),zero) $(DJ)

.PHONY: flush
flush: ## Vide toutes les données (garde le schéma)
	 $(MANAGE) flush $(DJ)

.PHONY: dumpdata
dumpdata: ## Exporte en JSON : make dumpdata APP=catalog > data.json
	 $(MANAGE) dumpdata $(APP) --indent 2 $(DJ)

.PHONY: loaddata
loaddata: ## Importe des fixtures : make loaddata FILE=fixtures/x.json
	 $(MANAGE) loaddata $(FILE) $(DJ)

# =============================================================================
##@ Comptes & apps Django
# =============================================================================

.PHONY: superuser
superuser: ## Crée un superutilisateur Django (interactif)
	 $(MANAGE) createsuperuser $(DJ)

.PHONY: create-user
create-user: ## Crée un compte : make create-user ARGS="--email a@b.ga --name X --role ADMIN"
	$(MANAGE) create_user $(ARGS) $(DJ)

.PHONY: seed
seed: ## Données de démo fictives (idempotent) ; ARGS="--with-users --with-sales" pour comptes + historique de ventes
	$(MANAGE) seed_demo $(ARGS) $(DJ)

.PHONY: changepassword
changepassword: ## Change un mot de passe : make changepassword EMAIL=admin@gtv.ga
	 $(MANAGE) changepassword $(EMAIL) $(DJ)

.PHONY: startapp
startapp: ## Nouvelle app Django : make startapp APP=monapp
	 @$(TASKS) startapp $(APP)

.PHONY: clearsessions
clearsessions: ## Purge les sessions expirées
	 $(MANAGE) clearsessions $(DJ)

.PHONY: legacy-create-user
legacy-create-user: ## (Express) make legacy-create-user ARGS="--email a@b.ga --name X --role ADMIN"
	 npm --prefix $(LEGACY_DIR) run create-user -- $(ARGS)

# =============================================================================
##@ Qualité : tests, lint, typage
# =============================================================================

.PHONY: test
test: test-backend test-frontend ## Lance tous les tests

.PHONY: test-backend
test-backend: ## Tests pytest (ARGS="-k nom" pour filtrer)
	 $(PY) -m pytest $(BACKEND_DIR) $(ARGS)

.PHONY: test-backend-fresh
test-backend-fresh: ## Tests pytest en recréant la base de test
	 $(PY) -m pytest $(BACKEND_DIR) --create-db $(ARGS)

.PHONY: test-cov
test-cov: ## Tests avec couverture (terminal + HTML dans backend/htmlcov)
	 $(PY) -m pytest $(BACKEND_DIR) --cov=$(BACKEND_DIR) --cov-report=term-missing --cov-report=html:$(BACKEND_DIR)/htmlcov $(ARGS)

.PHONY: test-app
test-app: ## Tests d'une seule app : make test-app APP=quotes
	 $(PY) -m pytest $(BACKEND_DIR)/$(APP) $(ARGS)

.PHONY: test-frontend
test-frontend: typecheck-frontend ## Frontend : aucun script de test, exécute le typecheck

.PHONY: test-legacy
test-legacy: ## Tests Jest de l'ancien backend Express (avec couverture)
	 npm --prefix $(LEGACY_DIR) test

.PHONY: lint
lint: lint-backend ## Lint (ruff)

.PHONY: lint-backend
lint-backend: ## ruff check
	 $(PY) -m ruff check $(BACKEND_DIR)

.PHONY: lint-fix
lint-fix: ## ruff check --fix
	 $(PY) -m ruff check $(BACKEND_DIR) --fix

.PHONY: format
format: ## ruff format
	 $(PY) -m ruff format $(BACKEND_DIR)

.PHONY: format-check
format-check: ## Vérifie le formatage sans modifier
	 $(PY) -m ruff format $(BACKEND_DIR) --check

.PHONY: check
check: ## Vérifications système Django
	 $(MANAGE) check $(DJ)

.PHONY: check-deploy
check-deploy: ## Vérifications de déploiement (réglages prod)
	 $(MANAGE) check --deploy --settings=gtvmediasales.settings.prod

.PHONY: check-warnings
check-warnings: ## manage.py check avec dépréciations en erreur
	 $(PY) -W error::DeprecationWarning $(BACKEND_DIR)/manage.py check $(DJ)

.PHONY: typecheck
typecheck: typecheck-frontend ## Vérification TypeScript

.PHONY: typecheck-frontend
typecheck-frontend: ## tsc --noEmit (frontend)
	 npm run typecheck

.PHONY: typecheck-legacy
typecheck-legacy: ## tsc --noEmit (Express)
	 npm --prefix $(LEGACY_DIR) run typecheck

.PHONY: ci
ci: lint format-check check migrate-check test typecheck build ## Pipeline complète (lint, checks, tests, typage, build)

# =============================================================================
##@ Build & production
# =============================================================================

.PHONY: build
build: build-frontend ## Build de production

.PHONY: build-frontend
build-frontend: ## vite build -> frontend/dist
	 npm run build

.PHONY: build-legacy
build-legacy: ## Compile l'ancien backend Express (tsc -> dist/)
	 npm --prefix $(LEGACY_DIR) run build

.PHONY: start-legacy
start-legacy: ## Lance l'ancien backend Express compilé
	 npm --prefix $(LEGACY_DIR) start

.PHONY: collectstatic
collectstatic: ## Collecte les fichiers statiques Django (STATIC_ROOT)
	 $(MANAGE) collectstatic --noinput $(DJ)

.PHONY: deploy-prep
deploy-prep: ## Prépare un déploiement : deps prod, build, statiques, migrations, check
	 @$(MAKE) --no-print-directory install-backend-prod
	 @$(MAKE) --no-print-directory build-frontend
	 @$(MAKE) --no-print-directory collectstatic SETTINGS=gtvmediasales.settings.prod
	 @$(MAKE) --no-print-directory migrate SETTINGS=gtvmediasales.settings.prod
	 @$(MAKE) --no-print-directory check-deploy

# =============================================================================
##@ Nettoyage
# =============================================================================

.PHONY: clean
clean: clean-py clean-frontend ## Supprime caches et builds

.PHONY: clean-py
clean-py: ## Supprime __pycache__, .pytest_cache, .ruff_cache, htmlcov, .coverage
	 @$(TASKS) clean-py

.PHONY: clean-frontend
clean-frontend: ## Supprime frontend/dist et le cache Vite
	 @$(TASKS) clean-frontend

.PHONY: clean-all
clean-all: ## Supprime aussi venv et node_modules (réinstallation nécessaire)
	 @$(TASKS) clean-all
