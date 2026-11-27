# backend/accounts/throttling.py
"""Limiteur de tentatives de connexion (tâche I3) — remplace ``attemptLimiter.ts``.

Fenêtre fixe de 15 min : 5 échecs par couple IP+email, 30 par IP. Au-delà, 429 jusqu'à la fin
de la fenêtre. L'état vit dans le cache Django : ``LocMemCache`` en dev (un seul processus),
cache en BASE en production (partagé entre les workers Gunicorn, voir ``settings/prod.py``).
"""

import hashlib
import math
import time

from django.core.cache import cache

WINDOW_SECONDS = 15 * 60
MAX_FAILURES_PER_ACCOUNT_AND_IP = 5
MAX_FAILURES_PER_IP = 30


class AttemptCounter:
    def __init__(self, prefix: str, max_attempts: int, window: int = WINDOW_SECONDS) -> None:
        self.prefix = prefix
        self.max_attempts = max_attempts
        self.window = window

    def _keys(self, key: str) -> tuple[str, str]:
        # Clé hachée : l'email peut contenir des caractères interdits dans une clé de cache.
        base = f"login:{self.prefix}:{hashlib.sha256(key.encode()).hexdigest()}"
        return base, f"{base}:reset"

    def retry_after(self, key: str) -> int:
        """Secondes restantes avant déblocage, 0 si la clé n'est pas bloquée."""
        count_key, reset_key = self._keys(key)
        if cache.get(count_key, 0) < self.max_attempts:
            return 0
        reset_at = cache.get(reset_key)
        if reset_at is None:
            return self.window
        return max(0, math.ceil(reset_at - time.time()))

    def record_failure(self, key: str) -> None:
        count_key, reset_key = self._keys(key)
        if cache.add(count_key, 0, self.window):  # premier échec de la fenêtre
            cache.set(reset_key, time.time() + self.window, self.window)
        try:
            cache.incr(count_key)
        except ValueError:  # la clé a expiré entre-temps
            cache.set(count_key, 1, self.window)

    def reset(self, key: str) -> None:
        cache.delete_many(self._keys(key))


class LoginLimiter:
    def __init__(self) -> None:
        self.per_account = AttemptCounter("acct", MAX_FAILURES_PER_ACCOUNT_AND_IP)
        self.per_ip = AttemptCounter("ip", MAX_FAILURES_PER_IP)

    @staticmethod
    def _account_key(ip: str | None, email: str) -> str:
        return f"{ip or ''}|{email}"

    def retry_after(self, ip: str | None, email: str) -> int:
        return max(
            self.per_account.retry_after(self._account_key(ip, email)),
            self.per_ip.retry_after(ip or ""),
        )

    def record_failure(self, ip: str | None, email: str) -> None:
        self.per_account.record_failure(self._account_key(ip, email))
        self.per_ip.record_failure(ip or "")

    def reset_account(self, ip: str | None, email: str) -> None:
        """Connexion réussie : remet à zéro le compteur IP+email (pas celui de l'IP seule)."""
        self.per_account.reset(self._account_key(ip, email))
