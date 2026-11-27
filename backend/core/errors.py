# backend/core/errors.py
"""Erreur métier renvoyée telle quelle au client (tâche H1).

Équivalent de ``AppError.ts`` : le gestionnaire d'exceptions DRF la transforme en
``{ "error": { "code": ..., "message": ... } }`` avec le statut HTTP voulu.

    raise AppError(401, "INVALID_CREDENTIALS", "Identifiants invalides")
    raise AppError(429, "TOO_MANY_ATTEMPTS", "Trop de tentatives", headers={"Retry-After": "900"})
"""


class AppError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.headers = dict(headers or {})
