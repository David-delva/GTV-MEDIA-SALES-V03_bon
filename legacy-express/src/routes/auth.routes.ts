// =============================================================================
// GTV Media Sales — Routes d'authentification
//   POST /api/auth/login   { email, password } -> { data: { token, user } }
//   GET  /api/auth/me      (Bearer)            -> { data: { user } }
// =============================================================================

import { Router } from 'express';
import { AppError } from '../errors/AppError';
import { asyncHandler } from '../middleware/asyncHandler';
import { AttemptLimiter } from '../middleware/attemptLimiter';
import { authenticate } from '../middleware/authenticate';
import { normalizeEmail, type AuthService } from '../services/authService';

const WINDOW_MS = 15 * 60 * 1000;
const MAX_FAILURES_PER_ACCOUNT_AND_IP = 5;
const MAX_FAILURES_PER_IP = 30;

export function parseLoginBody(body: unknown): { email: string; password: string } {
  const b = (typeof body === 'object' && body !== null ? body : {}) as Record<string, unknown>;
  const { email, password } = b;

  if (typeof email !== 'string' || typeof password !== 'string') {
    throw new AppError(400, 'VALIDATION_ERROR', 'Email et mot de passe requis');
  }
  const cleanEmail = normalizeEmail(email);
  if (cleanEmail.length < 3 || cleanEmail.length > 150 || !cleanEmail.includes('@')) {
    throw new AppError(400, 'VALIDATION_ERROR', 'Adresse email invalide');
  }
  // bcrypt ne lit que 72 octets : on plafonne pour éviter de hacher des entrées énormes.
  if (password.length === 0 || password.length > 128) {
    throw new AppError(400, 'VALIDATION_ERROR', 'Mot de passe invalide');
  }
  return { email: cleanEmail, password };
}

export function authRoutes(service: AuthService): Router {
  const router = Router();
  const perAccount = new AttemptLimiter(MAX_FAILURES_PER_ACCOUNT_AND_IP, WINDOW_MS);
  const perIp = new AttemptLimiter(MAX_FAILURES_PER_IP, WINDOW_MS);
  console.log(5)

  router.post(
    '/login',
    asyncHandler(async (req, res) => {
      const { email, password } = parseLoginBody(req.body);
      const ip = req.ip ?? '';
      const accountKey = `${ip}|${email}`;

      const wait = Math.max(perAccount.retryAfterSeconds(accountKey), perIp.retryAfterSeconds(ip));
      if (wait > 0) {
        throw new AppError(
          429,
          'TOO_MANY_ATTEMPTS',
          `Trop de tentatives. Réessayez dans ${Math.ceil(wait / 60)} minute(s).`,
          { 'Retry-After': String(wait) },
        );
      }

      try {
        const result = await service.login(email, password, { ip: req.ip, userAgent: req.get('user-agent') });
        perAccount.reset(accountKey);
        res.set('Cache-Control', 'no-store').json({ data: result });
      } catch (err) {
        if (err instanceof AppError && err.code === 'INVALID_CREDENTIALS') {
          perAccount.recordFailure(accountKey);
          perIp.recordFailure(ip);
        }
        throw err;
      }
    }),
  );

  router.get('/me', authenticate(service), (req, res) => {
    res.set('Cache-Control', 'no-store').json({ data: { user: req.user } });
  });

  return router;
}
