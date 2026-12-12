#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""

import os
import subprocess
import sys
from pathlib import Path

VENV = Path(__file__).resolve().parent / ".venv"
VENV_PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def main():
    """Run administrative tasks."""
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "gtvmediasales.settings.dev")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        # Virtualenv non activé : on relance la commande avec backend/.venv.
        if VENV_PYTHON.exists() and Path(sys.prefix).resolve() != VENV:
            sys.exit(subprocess.call([str(VENV_PYTHON), *sys.argv]))
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
