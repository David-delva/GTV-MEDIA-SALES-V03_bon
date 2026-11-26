// =============================================================================
// GTV Media Sales — Service d'authentification
// - login : email + mot de passe -> JWT (HS256)
// - authenticate : vérifie un JWT ET l'état actuel du compte en base
//   (compte désactivé ou mot de passe réinitialisé => session révoquée,
//    grâce à la colonne user.password_version de la migration 007)
// =============================================================================

import { isIP } from 'node:net';
import { randomBytes } from 'node:crypto';
import bcrypt from 'bcrypt';
import jwt from 'jsonwebtoken';
import { AppError } from '../errors/AppError';
import type { AuthUser, UserRole } from '../types/auth';

export const BCRYPT_COST = 12;

/** Sous-ensemble de pg.Pool utilisé ici (facilite les tests). */
export interface Queryable {
  query(text: string, params?: unknown[]): Promise<{ rows: any[] }>;
}

export interface AuthServiceConfig {
  db: Queryable;
  jwtSecret: string;
  jwtExpiresIn: string;
}

export interface RequestContext {
  ip?: string;
  userAgent?: string;
}

export interface LoginResult {
  token: string;
  user: AuthUser;
}

interface UserRow {
  id: string;
  email: string;
  name: string;
  role: UserRole;
  is_active: boolean;
  password_version: number;
  password_hash?: string;
}

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function normalizeEmail(email: string): string {
  return email.trim().toLowerCase();
}

function toAuthUser(row: UserRow): AuthUser {
  return { id: row.id, email: row.email, name: row.name, role: row.role };
}

export function createAuthService({ db, jwtSecret, jwtExpiresIn }: AuthServiceConfig) {
  // Hash factice : comparé quand l'email n'existe pas, pour que le temps de réponse
  // ne révèle pas si un compte existe (attaque par énumération).
  let dummyHash: Promise<string> | undefined;
  const getDummyHash = () => (dummyHash ??= bcrypt.hash(randomBytes(16).toString('hex'), BCRYPT_COST));

  async function audit(action: string, userId: string, ctx: RequestContext): Promise<void> {
    try {
      await db.query(
        `INSERT INTO audit_log (user_id, action, entity, entity_id, ip, user_agent)
         VALUES ($1, $2, 'user', $1, $3, $4)`,
        [userId, action, ctx.ip && isIP(ctx.ip) ? ctx.ip : null, ctx.userAgent?.slice(0, 500) ?? null],
      );
    } catch (err) {
      // Un échec de journalisation ne doit jamais bloquer (ni faire échouer) la connexion.
      console.error('[auth] Écriture audit_log impossible :', err instanceof Error ? err.message : err);
    }
  }

  async function login(emailInput: string, password: string, ctx: RequestContext = {}): Promise<LoginResult> {
    const { rows } = await db.query(
      `SELECT id, email, name, role, is_active, password_version, password_hash
         FROM "user"
        WHERE lower(email) = $1`,
      [normalizeEmail(emailInput)],
    );
    const row: UserRow | undefined = rows[0];

    const passwordOk = await bcrypt.compare(password, row?.password_hash ?? (await getDummyHash()));

    if (!row || !passwordOk) {
      if (row) await audit('LOGIN_FAILED', row.id, ctx);
      // Même message que l'email soit inconnu ou le mot de passe faux.
      throw new AppError(401, 'INVALID_CREDENTIALS', 'Identifiants incorrects');
    }

    // Vérifié APRÈS le mot de passe : on ne révèle l'état du compte qu'à son propriétaire.
    if (!row.is_active) {
      await audit('LOGIN_DENIED_INACTIVE', row.id, ctx);
      throw new AppError(403, 'ACCOUNT_DISABLED', 'Ce compte est désactivé. Contactez un administrateur.');
    }

    const token = jwt.sign({ role: row.role, pv: row.password_version }, jwtSecret, {
      algorithm: 'HS256',
      subject: row.id,
      expiresIn: jwtExpiresIn as jwt.SignOptions['expiresIn'],
    });

    await audit('LOGIN_SUCCESS', row.id, ctx);
    return { token, user: toAuthUser(row) };
  }

  async function authenticate(token: string): Promise<AuthUser> {
    let payload: jwt.JwtPayload;
    try {
      const decoded = jwt.verify(token, jwtSecret, { algorithms: ['HS256'] });
      if (typeof decoded === 'string') throw new Error('payload invalide');
      payload = decoded;
    } catch (err) {
      if (err instanceof Error && err.name === 'TokenExpiredError') {
        throw new AppError(401, 'TOKEN_EXPIRED', 'Session expirée, veuillez vous reconnecter');
      }
      throw new AppError(401, 'INVALID_TOKEN', 'Session invalide, veuillez vous reconnecter');
    }

    if (typeof payload.sub !== 'string' || !UUID_RE.test(payload.sub)) {
      throw new AppError(401, 'INVALID_TOKEN', 'Session invalide, veuillez vous reconnecter');
    }

    const { rows } = await db.query(
      `SELECT id, email, name, role, is_active, password_version FROM "user" WHERE id = $1`,
      [payload.sub],
    );
    const row: UserRow | undefined = rows[0];

    if (!row || !row.is_active || row.password_version !== payload.pv) {
      throw new AppError(401, 'SESSION_REVOKED', 'Session révoquée, veuillez vous reconnecter');
    }
    return toAuthUser(row);
  }

  return { login, authenticate };
}

export type AuthService = ReturnType<typeof createAuthService>;
