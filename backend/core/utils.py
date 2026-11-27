# backend/core/utils.py
"""Utilitaires transverses."""

import ipaddress

from django.conf import settings


def get_client_ip(request) -> str | None:
    """IP du client, ou ``None`` si elle est introuvable ou invalide.

    Derrière un reverse proxy (``TRUST_PROXY=true``), on lit la DERNIÈRE adresse de
    ``X-Forwarded-For`` : c'est celle que NOTRE proxy a vue. Les adresses plus à gauche sont
    fournies par le client et donc falsifiables (équivalent d'Express ``trust proxy = 1``).
    Sans ``TRUST_PROXY``, l'en-tête est ignoré et on utilise ``REMOTE_ADDR``.
    """
    meta = request.META
    candidates: list[str] = []
    if settings.TRUST_PROXY:
        forwarded = meta.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            candidates.append(forwarded.split(",")[-1].strip())
    candidates.append(meta.get("REMOTE_ADDR", ""))
    for candidate in candidates:
        try:
            return str(ipaddress.ip_address(candidate))
        except ValueError:
            continue
    return None
