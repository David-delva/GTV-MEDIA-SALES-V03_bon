from gtvmediasales.env import get_bool, get_str

from .base import *  # noqa: F403

DEBUG = get_bool("DEBUG", True)

# Syntaxe MAILERS de Django 6.1. En développement, AUCUN e-mail ne part : chaque message (PDF
# joints compris) est écrit dans backend/sent_emails/*.log (ouvrable comme un .eml).
# EMAIL_DEV_BACKEND=console pour les afficher dans le terminal à la place.
if (
    get_str("EMAIL_DEV_BACKEND", "file") == "smtp"
):  # test d'envoi réel depuis le poste de développement
    MAILERS = smtp_mailers()  # noqa: F405
elif get_str("EMAIL_DEV_BACKEND", "file") == "console":
    MAILERS = {"default": {"BACKEND": "django.core.mail.backends.console.EmailBackend"}}
else:
    MAILERS = {
        "default": {
            "BACKEND": "django.core.mail.backends.filebased.EmailBackend",
            "OPTIONS": {"file_path": str(BASE_DIR / "sent_emails")},  # noqa: F405
        },
    }
