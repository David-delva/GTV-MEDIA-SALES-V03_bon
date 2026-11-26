import { Router } from 'express';
import type { Pool } from 'pg';
import type { AppEnv } from '../config/env';
import { AppError } from '../errors/AppError';
import { asyncHandler } from '../middleware/asyncHandler';
import { createAuthService } from '../services/authService';
import { authRoutes } from './auth.routes';

export function buildRouter(db: Pool, env: AppEnv): Router {
  const router = Router();
  console.log(router)
  const authService = createAuthService({
    db,
    jwtSecret: env.jwtSecret,
    jwtExpiresIn: env.jwtExpiresIn,
  });

  router.get(
    '/health',
    asyncHandler(async (_req, res) => {
      try {
        await db.query('SELECT 1');
        res.json({ status: 'ok', database: 'up' });
      } catch {
        res.status(503).json({ status: 'degraded', database: 'down' });
      }
    }),
  );

  router.use('/auth', authRoutes(authService));

  // Toute route /api inconnue -> 404 au même format que les autres erreurs
  router.use((_req, _res, next) => next(new AppError(404, 'NOT_FOUND', 'Route introuvable')));

  return router;
}
