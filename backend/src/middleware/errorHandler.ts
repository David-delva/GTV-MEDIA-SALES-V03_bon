import type { Request, Response, NextFunction } from 'express';
import { AppError } from '../errors/AppError';

// Format de réponse d'erreur attendu par le frontend (services/api.ts) :
//   { error: { code: string, message: string } }
export function errorHandler(err: unknown, _req: Request, res: Response, _next: NextFunction) {
  if (err instanceof AppError) {
    res.set(err.headers).status(err.status).json({ error: { code: err.code, message: err.message } });
    return;
  }

  // JSON invalide envoyé par le client (erreur levée par express.json)
  if (typeof err === 'object' && err !== null && (err as { type?: string }).type === 'entity.parse.failed') {
    res.status(400).json({ error: { code: 'INVALID_JSON', message: 'Corps de requête JSON invalide' } });
    return;
  }

  console.error(err);
  res.status(500).json({ error: { code: 'INTERNAL_ERROR', message: 'Erreur interne du serveur' } });
}
