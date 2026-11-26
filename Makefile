# =============================================================================
# GTV Media Sales — Makefile
#   Backend  : Django 6 + DRF + PostgreSQL        (backend/)
#   Frontend : React + Vite + Tailwind (workspace) (frontend/)
#   Legacy   : ancien backend Express (à retirer)  (legacy-express/)
#
# Usage : make help
# =============================================================================

.DEFAULT_GOAL := help
SHELL := /bin/bash

# --- Variables ---------------------------------------------------------------
BACKEND_DIR   := backend
FRONTEND_DIR  := frontend
LEGACY_DIR    := legacy-express

VENV          := $(BACKEND_DIR)/.venv
PY            := $(abspath $(VENV))/bin/python
PIP           := uv pip
PYTHON_VERSION := 3.14

# Réglages Django (dev par défaut ; make X SETTINGS=gtvmediasales.settings.prod)
SETTINGS      ?= gtvmediasales.settings.dev
HOST          ?= 127.0.0.1
PORT          ?= 8000
MANAGE        := cd $(BACKEND_DIR) && DJANGO_SETTINGS_MODULE=$(SETTINGS) $(PY) manage.py

# Base de données : valeurs lues dans backend/.env si présent
-include $(BACKEND_DIR)/.env
DB_HOST ?= localhost
DB_PORT ?= 5432
DB_NAME ?= gtv_media_sales
DB_USER ?= postgres
PSQL_OPTS := -h $(DB_HOST) -p $(DB_PORT) -U $(DB_USER)

# Arguments libres : make test ARGS="-k login", make migrate APP=quotes ...
ARGS ?=
APP  ?=
NAME ?=

# Couleurs
C_B := \033[1m
C_G := \033[32m
C_R := \033[0m

.PHONY: help
help: ## Affiche cette aide
	@printf "$(C_B)GTV Media Sales — commandes disponibles$(C_R)\n"
	@awk 'BEGIN {FS = ":.*##"} \
		/^##@/ { printf "\n$(C_B)%s$(C_R)\n", substr($$0, 5); next } \
		/^[a-zA-Z0-9_.-]+:.*##/ { printf "  $(C_G)%-26s$(C_R) %s\n", $$1, $$2 }' $(MAKEFILE_LIST)
	@printf "\nVariables : SETTINGS, HOST, PORT, APP, NAME, ARGS (ex: make test ARGS=\"-k login\")\n"

# =============================================================================
##@ Installation & configuration
# =============================================================================

.PHONY: setup
setup: env install secret-key db-create migrate ## Installation complète (env, dépendances, clé, base, migrations)
	@echo "✔ Projet prêt. Lancez : make dev (après avoir renseigné backend/.env)"

.PHONY: install
install: install-backend install-frontend ## Installe backend + frontend

.PHONY: venv
venv: ## Crée le venv Python (uv, sinon python -m venv)
	@test -d $(VENV) || (uv venv --python $(PYTHON_VERSION) $(VENV) 2>/dev/null || python$(PYTHON_VERSION) -m venv $(VENV))

.PHONY: install-backend
install-backend: venv ## Installe les dépendances Python (dev incluses)
	@if command -v uv >/dev/null 2>&1; then \
		cd $(BACKEND_DIR) && VIRTUAL_ENV=$(abspath $(VENV)) uv pip install -r requirements-dev.txt; \
	else \
		$(PY) -m pip install -r $(BACKEND_DIR)/requirements-dev.txt; \
	fi

.PHONY: install-backend-prod
install-backend-prod: venv ## Installe uniquement les dépendances de production
	@if command -v uv >/dev/null 2>&1; then \
		cd $(BACKEND_DIR) && VIRTUAL_ENV=$(abspath $(VENV)) uv pip install -r requirements.txt; \
	else \
		$(PY) -m pip install -r $(BACKEND_DIR)/requirements.txt; \
	fi

.PHONY: install-frontend
install-frontend: ## Installe les dépendances npm (workspaces, depuis la racine)
	npm install

.PHONY: install-legacy
install-legacy: ## Installe les dépendances de l'ancien backend Express
	npm --prefix $(LEGACY_DIR) install

.PHONY: bootstrap-backend
bootstrap-backend: ## Script de bootstrap Python 3.14 + gel des versions (scripts/bootstrap_backend.sh)
	bash scripts/bootstrap_backend.sh

.PHONY: freeze
freeze: ## Recompile requirements.txt et requirements-dev.txt depuis les .in
	cd $(BACKEND_DIR) && uv pip compile requirements.in -o requirements.txt --python-version $(PYTHON_VERSION)
	cd $(BACKEND_DIR) && uv pip compile requirements-dev.in -o requirements-dev.txt --python-version $(PYTHON_VERSION)

.PHONY: upgrade-deps
upgrade-deps: ## Met à jour les dépendances Python (recompile avec --upgrade)
	cd $(BACKEND_DIR) && uv pip compile requirements.in -o requirements.txt --python-version $(PYTHON_VERSION) --upgrade
	cd $(BACKEND_DIR) && uv pip compile requirements-dev.in -o requirements-dev.txt --python-version $(PYTHON_VERSION) --upgrade

.PHONY: outdated-frontend
outdated-frontend: ## Liste les paquets npm obsolètes
	npm outdated --workspaces --include-workspace-root || true

.PHONY: env
env: ## Crée backend/.env et frontend/.env depuis les .env.example (sans écraser)
	@test -f $(BACKEND_DIR)/.env  || (cp $(BACKEND_DIR)/.env.example  $(BACKEND_DIR)/.env  && echo "✔ backend/.env créé")
	@test -f $(FRONTEND_DIR)/.env || (cp $(FRONTEND_DIR)/.env.example $(FRONTEND_DIR)/.env && echo "✔ frontend/.env créé")

.PHONY: secret-key
secret-key: ## Génère DJANGO_SECRET_KEY dans backend/.env si elle est vide
	@test -f $(BACKEND_DIR)/.env || $(MAKE) env
	@if grep -qE '^DJANGO_SECRET_KEY=$$' $(BACKEND_DIR)/.env; then \
		KEY=$$($(PY) -c 'import secrets; print(secrets.token_urlsafe(64))'); \
		sed -i.bak "s|^DJANGO_SECRET_KEY=$$|DJANGO_SECRET_KEY=$$KEY|" $(BACKEND_DIR)/.env && rm -f $(BACKEND_DIR)/.env.bak; \
		echo "✔ DJANGO_SECRET_KEY générée"; \
	else echo "DJANGO_SECRET_KEY déjà définie"; fi

.PHONY: print-secret
print-secret: ## Affiche une clé secrète aléatoire (sans l'écrire)
	@$(PY) -c 'import secrets; print(secrets.token_urlsafe(64))'

# =============================================================================
##@ Développement
# =============================================================================

.PHONY: dev
dev: ## Lance backend Django + frontend Vite en parallèle
	@$(MAKE) -j2 --no-print-directory backend-run frontend-dev

.PHONY: backend-run
backend-run: ## Serveur Django (HOST:PORT, défaut 127.0.0.1:8000)
	$(MANAGE) runserver $(HOST):$(PORT)

.PHONY: frontend-dev
frontend-dev: ## Serveur Vite (http://localhost:5173)
	npm run dev:frontend

.PHONY: frontend-preview
frontend-preview: ## Prévisualise le build du frontend
	npm run preview -w $(FRONTEND_DIR)

.PHONY: legacy-dev
legacy-dev: ## Ancien backend Express en watch (port 3000)
	npm --prefix $(LEGACY_DIR) run dev

.PHONY: shell
shell: ## Shell Django
	$(MANAGE) shell

.PHONY: dbshell
dbshell: ## Console psql via Django
	$(MANAGE) dbshell

.PHONY: db-create
db-create: ## Crée la base PostgreSQL (DB_NAME) si absente
	@psql $(PSQL_OPTS) -tc "SELECT 1 FROM pg_database WHERE datname='$(DB_NAME)'" | grep -q 1 \
		|| createdb $(PSQL_OPTS) $(DB_NAME)
	@echo "✔ Base $(DB_NAME) disponible"

.PHONY: db-drop
db-drop: ## Supprime la base (confirmation demandée)
	@read -p "Supprimer la base '$(DB_NAME)' ? [y/N] " a; [ "$$a" = "y" ] && dropdb $(PSQL_OPTS) --if-exists $(DB_NAME) || echo "Annulé"

.PHONY: db-reset
db-reset: db-drop db-create migrate ## Recrée la base puis applique les migrations

.PHONY: db-backup
db-backup: ## Sauvegarde SQL vers backups/<DB_NAME>_<date>.sql
	@mkdir -p backups
	pg_dump $(PSQL_OPTS) $(DB_NAME) > backups/$(DB_NAME)_$$(date +%Y%m%d_%H%M%S).sql
	@echo "✔ Sauvegarde dans backups/"

.PHONY: db-restore
db-restore: ## Restaure un dump : make db-restore FILE=backups/xxx.sql
	@test -n "$(FILE)" || (echo "Précisez FILE=chemin.sql" && exit 1)
	psql $(PSQL_OPTS) -d $(DB_NAME) -f $(FILE)

.PHONY: legacy-db-apply
legacy-db-apply: ## Applique les anciennes migrations SQL 001→010 (legacy-express/db)
	@for f in $(LEGACY_DIR)/db/*.sql; do echo "→ $$f"; psql $(PSQL_OPTS) -d $(DB_NAME) -f "$$f"; done

.PHONY: makemigrations
makemigrations: ## Génère les migrations (APP=quotes NAME=ma_migration optionnels)
	$(MANAGE) makemigrations $(APP) $(if $(NAME),--name $(NAME),)

.PHONY: migrate
migrate: ## Applique les migrations (APP=quotes optionnel)
	$(MANAGE) migrate $(APP)

.PHONY: showmigrations
showmigrations: ## Liste l'état des migrations
	$(MANAGE) showmigrations $(APP)

.PHONY: sqlmigrate
sqlmigrate: ## SQL d'une migration : make sqlmigrate APP=quotes NAME=0001
	$(MANAGE) sqlmigrate $(APP) $(NAME)

.PHONY: migrate-check
migrate-check: ## Échoue si des modèles n'ont pas de migration (utile en CI)
	$(MANAGE) makemigrations --check --dry-run

.PHONY: rollback
rollback: ## Annule les migrations d'une app : make rollback APP=quotes NAME=zero
	$(MANAGE) migrate $(APP) $(or $(NAME),zero)

.PHONY: flush
flush: ## Vide toutes les données (garde le schéma)
	$(MANAGE) flush

.PHONY: dumpdata
dumpdata: ## Exporte les données en JSON : make dumpdata APP=catalog > data.json
	$(MANAGE) dumpdata $(APP) --indent 2

.PHONY: loaddata
loaddata: ## Importe des fixtures : make loaddata FILE=fixtures/x.json
	@test -n "$(FILE)" || (echo "Précisez FILE=chemin.json" && exit 1)
	$(MANAGE) loaddata $(abspath $(FILE))

# =============================================================================
##@ Comptes & apps Django
# =============================================================================

.PHONY: superuser
superuser: ## Crée un superutilisateur Django (interactif)
	$(MANAGE) createsuperuser

.PHONY: changepassword
changepassword: ## Change un mot de passe : make changepassword USER=email
	$(MANAGE) changepassword $(USER)

.PHONY: startapp
startapp: ## Nouvelle app Django : make startapp APP=monapp
	@test -n "$(APP)" || (echo "Précisez APP=nom" && exit 1)
	$(MANAGE) startapp $(APP)

.PHONY: clearsessions
clearsessions: ## Purge les sessions expirées
	$(MANAGE) clearsessions

.PHONY: legacy-create-user
legacy-create-user: ## (Express) Crée un compte : make legacy-create-user ARGS='--email a@b.ga --name "X" --role ADMIN'
	npm --prefix $(LEGACY_DIR) run create-user -- $(ARGS)

# =============================================================================
##@ Qualité : tests, lint, typage
# =============================================================================

.PHONY: test
test: test-backend test-frontend ## Lance tous les tests

.PHONY: test-backend
test-backend: ## Tests pytest (ARGS="-k nom" pour filtrer)
	cd $(BACKEND_DIR) && $(PY) -m pytest $(ARGS)

.PHONY: test-backend-fresh
test-backend-fresh: ## Tests pytest en recréant la base de test
	cd $(BACKEND_DIR) && $(PY) -m pytest --create-db $(ARGS)

.PHONY: test-cov
test-cov: ## Tests avec couverture (rapport terminal + HTML)
	cd $(BACKEND_DIR) && $(PY) -m pytest --cov --cov-report=term-missing --cov-report=html $(ARGS)

.PHONY: test-app
test-app: ## Tests d'une seule app : make test-app APP=quotes
	@test -n "$(APP)" || (echo "Précisez APP=nom" && exit 1)
	cd $(BACKEND_DIR) && $(PY) -m pytest $(APP) $(ARGS)

.PHONY: test-frontend
test-frontend: ## Tests frontend (aucun script de test défini : typecheck à la place)
	@$(MAKE) --no-print-directory typecheck-frontend

.PHONY: test-legacy
test-legacy: ## Tests Jest de l'ancien backend Express (avec couverture)
	npm --prefix $(LEGACY_DIR) test

.PHONY: lint
lint: lint-backend ## Lint (ruff)

.PHONY: lint-backend
lint-backend: ## ruff check
	cd $(BACKEND_DIR) && $(PY) -m ruff check .

.PHONY: lint-fix
lint-fix: ## ruff check --fix
	cd $(BACKEND_DIR) && $(PY) -m ruff check . --fix

.PHONY: format
format: ## ruff format
	cd $(BACKEND_DIR) && $(PY) -m ruff format .

.PHONY: format-check
format-check: ## Vérifie le formatage sans modifier
	cd $(BACKEND_DIR) && $(PY) -m ruff format . --check

.PHONY: check
check: ## Vérifications système Django
	$(MANAGE) check

.PHONY: check-deploy
check-deploy: ## Vérifications de déploiement (réglages prod)
	$(MAKE) --no-print-directory check-deploy-run SETTINGS=gtvmediasales.settings.prod

.PHONY: check-deploy-run
check-deploy-run:
	$(MANAGE) check --deploy

.PHONY: check-warnings
check-warnings: ## manage.py check avec dépréciations en erreur
	cd $(BACKEND_DIR) && DJANGO_SETTINGS_MODULE=$(SETTINGS) $(PY) -W error::DeprecationWarning manage.py check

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
	$(MANAGE) collectstatic --noinput

.PHONY: deploy-prep
deploy-prep: ## Prépare un déploiement : deps prod, build, statiques, migrations, check
	$(MAKE) --no-print-directory install-backend-prod
	$(MAKE) --no-print-directory build-frontend
	$(MAKE) --no-print-directory collectstatic SETTINGS=gtvmediasales.settings.prod
	$(MAKE) --no-print-directory migrate SETTINGS=gtvmediasales.settings.prod
	$(MAKE) --no-print-directory check-deploy

# =============================================================================
##@ Nettoyage
# =============================================================================

.PHONY: clean
clean: clean-py clean-frontend ## Supprime caches et builds

.PHONY: clean-py
clean-py: ## Supprime __pycache__, .pytest_cache, .ruff_cache, htmlcov, .coverage
	find $(BACKEND_DIR) -type d -name __pycache__ -not -path '*/.venv/*' -prune -exec rm -rf {} +
	rm -rf $(BACKEND_DIR)/.pytest_cache $(BACKEND_DIR)/.ruff_cache $(BACKEND_DIR)/htmlcov $(BACKEND_DIR)/.coverage

.PHONY: clean-frontend
clean-frontend: ## Supprime frontend/dist et le cache Vite
	rm -rf $(FRONTEND_DIR)/dist $(FRONTEND_DIR)/node_modules/.vite

.PHONY: clean-all
clean-all: clean ## Supprime aussi venv et node_modules (réinstallation nécessaire)
	rm -rf $(VENV) node_modules $(FRONTEND_DIR)/node_modules $(LEGACY_DIR)/node_modules $(LEGACY_DIR)/dist
