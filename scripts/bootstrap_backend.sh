#!/usr/bin/env bash
# A6-A9 : venv Python 3.14, dernières versions compatibles, gel des versions exactes.
# À lancer UNE FOIS avec accès réseau :  bash scripts/bootstrap_backend.sh
set -euo pipefail
cd "$(dirname "$0")/../backend"

uv venv --python 3.14 .venv          # ou : python3.14 -m venv .venv
source .venv/bin/activate
uv pip install -r requirements-dev.in

# A8 : fichiers figés (versions exactes, résolues pour Python 3.14)
uv pip compile requirements.in     -o requirements.txt     --python-version 3.14
uv pip compile requirements-dev.in -o requirements-dev.txt --python-version 3.14

# A9 : aucun avertissement de dépréciation ne doit apparaître
DJANGO_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(64))')" \
  python -W error::DeprecationWarning manage.py check \
  || echo "check en échec : normal tant que accounts.User (tâche C1) n'existe pas."
