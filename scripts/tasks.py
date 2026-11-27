#!/usr/bin/env python3
"""Tâches multiplateformes appelées par le Makefile (stdlib uniquement).

Usage : python scripts/tasks.py <tâche> [arguments]
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
LEGACY = ROOT / "legacy-express"
VENV = BACKEND / ".venv"
IS_WINDOWS = os.name == "nt"
VENV_PY = VENV / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")


# --- Utilitaires -------------------------------------------------------------
def run(cmd: list[str], **kwargs) -> None:
    print("$", " ".join(str(c) for c in cmd))
    subprocess.run([str(c) for c in cmd], check=True, **kwargs)


def python() -> str:
    return str(VENV_PY) if VENV_PY.exists() else sys.executable


def read_env() -> dict[str, str]:
    """Lit .env.development puis .env (les variables du système restent prioritaires)."""
    values: dict[str, str] = {}
    for name in (".env", ".env.development"):  # le second écrase le premier
        path = ROOT / name
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            values[key.strip()] = val.strip().strip('"').strip("'")
    values.update({k: v for k, v in os.environ.items() if k in values or k.startswith("DB_")})
    return values


def pg_env() -> tuple[dict[str, str], dict[str, str]]:
    env = read_env()
    proc_env = os.environ.copy()
    if env.get("DB_PASSWORD"):
        proc_env["PGPASSWORD"] = env["DB_PASSWORD"]
    return env, proc_env


def pg_args(env: dict[str, str]) -> list[str]:
    return [
        "-h", env.get("DB_HOST", "localhost"),
        "-p", env.get("DB_PORT", "5432"),
        "-U", env.get("DB_USER", "postgres"),
    ]


def need(tool: str) -> None:
    if shutil.which(tool) is None:
        sys.exit(f"Outil introuvable : {tool}. Installez le client PostgreSQL (psql, createdb, pg_dump).")


# --- Aide --------------------------------------------------------------------
def help_() -> None:
    print("GTV Media Sales — commandes disponibles (make <cible>)\n")
    for line in (ROOT / "Makefile").read_text(encoding="utf-8").splitlines():
        if line.startswith("##@"):
            print(f"\n{line[3:].strip()}")
        m = re.match(r"^([a-zA-Z0-9_-]+):.*?## (.*)$", line)
        if m:
            print(f"  {m.group(1):<22} {m.group(2)}")


# --- Environnement Python ----------------------------------------------------
def venv() -> None:
    if VENV_PY.exists():
        print(f"{VENV} existe déjà.")
        return
    if shutil.which("uv"):
        run(["uv", "venv", "--python", "3.14", str(VENV)])
    else:
        run([sys.executable, "-m", "venv", str(VENV)])


def pip_install(req: str) -> None:
    venv()
    if shutil.which("uv"):
        run(["uv", "pip", "install", "--python", str(VENV_PY), "-r", str(BACKEND / req)])
    else:
        run([str(VENV_PY), "-m", "pip", "install", "-r", str(BACKEND / req)])


def install_backend() -> None:
    pip_install("requirements-dev.txt")


def install_backend_prod() -> None:
    pip_install("requirements.txt")


def freeze(upgrade: bool = False) -> None:
    if not shutil.which("uv"):
        sys.exit("`uv` est requis pour figer les versions : https://docs.astral.sh/uv/")
    extra = ["--upgrade"] if upgrade else []
    for name in ("requirements", "requirements-dev"):
        run(["uv", "pip", "compile", str(BACKEND / f"{name}.in"), "-o", str(BACKEND / f"{name}.txt"),
             "--python-version", "3.14", *extra])


# --- .env --------------------------------------------------------------------
def env_() -> None:
    target, model = ROOT / ".env", ROOT / ".env.example"
    if target.exists():
        print(".env existe déjà (non écrasé).")
        return
    shutil.copy(model, target)
    print(".env créé depuis .env.example : renseignez DB_PASSWORD.")


def print_secret() -> None:
    print(secrets.token_urlsafe(64))


def secret_key() -> None:
    target = ROOT / ".env"
    if not target.exists():
        env_()
    text = target.read_text(encoding="utf-8")
    m = re.search(r"^DJANGO_SECRET_KEY=(.*)$", text, flags=re.M)
    if m and m.group(1).strip():
        print("DJANGO_SECRET_KEY déjà définie (non modifiée).")
        return
    key = secrets.token_urlsafe(64)
    if m:
        text = re.sub(r"^DJANGO_SECRET_KEY=.*$", f"DJANGO_SECRET_KEY={key}", text, flags=re.M)
    else:
        text += f"\nDJANGO_SECRET_KEY={key}\n"
    target.write_text(text, encoding="utf-8")
    print("DJANGO_SECRET_KEY générée dans .env.")


# --- Base de données ---------------------------------------------------------
def db_create() -> None:
    need("createdb")
    env, penv = pg_env()
    name = env.get("DB_NAME", "gtv_media_sales")
    res = subprocess.run(["createdb", *pg_args(env), name], env=penv, capture_output=True, text=True)
    if res.returncode == 0:
        print(f"Base {name} créée.")
    elif "already exists" in res.stderr or "existe déjà" in res.stderr:
        print(f"Base {name} déjà présente.")
    else:
        sys.exit(res.stderr)


def db_drop() -> None:
    need("dropdb")
    env, penv = pg_env()
    name = env.get("DB_NAME", "gtv_media_sales")
    if input(f"Supprimer DÉFINITIVEMENT la base « {name} » ? Tapez son nom pour confirmer : ").strip() != name:
        sys.exit("Annulé.")
    run(["dropdb", "--if-exists", *pg_args(env), name], env=penv)


def db_backup() -> None:
    need("pg_dump")
    env, penv = pg_env()
    name = env.get("DB_NAME", "gtv_media_sales")
    out_dir = ROOT / "backups"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / f"{name}_{datetime.now():%Y%m%d_%H%M%S}.sql"
    run(["pg_dump", *pg_args(env), "-f", str(out), name], env=penv)
    print(f"Sauvegarde : {out}")


def db_restore(file: str) -> None:
    need("psql")
    if not file:
        sys.exit("Usage : make db-restore FILE=backups/xxx.sql")
    env, penv = pg_env()
    run(["psql", *pg_args(env), "-d", env.get("DB_NAME", "gtv_media_sales"), "-f", file], env=penv)


def legacy_db_apply() -> None:
    need("psql")
    env, penv = pg_env()
    for sql in sorted((LEGACY / "db").glob("*.sql")):
        run(["psql", *pg_args(env), "-d", env.get("DB_NAME", "gtv_media_sales"), "-f", str(sql)], env=penv)


# --- Divers ------------------------------------------------------------------
def startapp(app: str) -> None:
    if not app:
        sys.exit("Usage : make startapp APP=monapp")
    target = BACKEND / app
    target.mkdir(exist_ok=True)
    run([python(), str(BACKEND / "manage.py"), "startapp", app, str(target),
         "--settings=gtvmediasales.settings.dev"])


def rmtree(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)
        print(f"supprimé : {path}")


def clean_py() -> None:
    for p in BACKEND.rglob("__pycache__"):
        rmtree(p)
    for name in (".pytest_cache", ".ruff_cache", "htmlcov"):
        rmtree(BACKEND / name)
        rmtree(ROOT / name)
    for name in (".coverage",):
        for base in (BACKEND, ROOT):
            (base / name).unlink(missing_ok=True)


def clean_frontend() -> None:
    rmtree(FRONTEND / "dist")
    rmtree(FRONTEND / "node_modules" / ".vite")


def clean_all() -> None:
    clean_py()
    clean_frontend()
    rmtree(VENV)
    rmtree(ROOT / "node_modules")
    rmtree(LEGACY / "node_modules")


TASKS = {
    "help": lambda a: help_(),
    "venv": lambda a: venv(),
    "install-backend": lambda a: install_backend(),
    "install-backend-prod": lambda a: install_backend_prod(),
    "freeze": lambda a: freeze(),
    "upgrade-deps": lambda a: freeze(upgrade=True),
    "env": lambda a: env_(),
    "secret-key": lambda a: secret_key(),
    "print-secret": lambda a: print_secret(),
    "db-create": lambda a: db_create(),
    "db-drop": lambda a: db_drop(),
    "db-backup": lambda a: db_backup(),
    "db-restore": lambda a: db_restore(a[0] if a else ""),
    "legacy-db-apply": lambda a: legacy_db_apply(),
    "startapp": lambda a: startapp(a[0] if a else ""),
    "clean-py": lambda a: clean_py(),
    "clean-frontend": lambda a: clean_frontend(),
    "clean-all": lambda a: clean_all(),
}


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] not in TASKS:
        help_()
        sys.exit(0 if len(sys.argv) < 2 else 1)
    try:
        TASKS[sys.argv[1]](sys.argv[2:])
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)


if __name__ == "__main__":
    main()
