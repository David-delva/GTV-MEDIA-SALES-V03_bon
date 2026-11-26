import type { Request, Response, NextFunction, RequestHandler } from 'express';
import { AppError } from '../errors/AppError';
import type { AuthService } from '../services/authService';
import type { AuthUser, UserRole } from '../types/auth';

declare global {
  // eslint-disable-next-line @typescript-eslint/no-namespace
  namespace Express {
    interface Request {
      /** Renseigné par `authenticate` */
      user?: AuthUser;
    }
  }
}

/** Exige un en-tête `Authorization: Bearer <jwt>` valide et un compte actif. */
export function authenticate(service: AuthService): RequestHandler {
  return (req: Request, _res: Response, next: NextFunction) => {
    const match = /^Bearer (.+)$/.exec(req.headers.authorization ?? '');
    if (!match) {
      return next(new AppError(401, 'UNAUTHENTICATED', 'Authentification requise'));
    }
    service
      .authenticate(match[1])
      .then((user) => {
        req.user = user;
        next();
      })
      .catch(next);
  };
}

/** À placer APRÈS `authenticate`. */
export function requireRole(...roles: UserRole[]): RequestHandler {
  return (req, _res, next) => {
    if (!req.user) return next(new AppError(401, 'UNAUTHENTICATED', 'Authentification requise'));
    if (!roles.includes(req.user.role)) {
      return next(new AppError(403, 'FORBIDDEN', 'Accès refusé pour votre rôle'));
    }
    next();
  };
}
