import bcrypt from 'bcrypt';
import jwt from 'jsonwebtoken';
import { createAuthService, type Queryable } from './authService';

const SECRET = 'x'.repeat(48);
const USER_ID = '11111111-1111-4111-8111-111111111111';

interface FakeUser {
  id: string; email: string; name: string; role: string;
  is_active: boolean; password_version: number; password_hash: string;
}

function makeDb(users: FakeUser[], opts: { auditFails?: boolean } = {}) {
  const audits: unknown[][] = [];
  const db: Queryable = {
    async query(text, params = []) {
      if (text.includes('INSERT INTO audit_log')) {
        if (opts.auditFails) throw new Error('audit indisponible');
        audits.push(params);
        return { rows: [] };
      }
      if (text.includes('lower(email)')) return { rows: users.filter((u) => u.email.toLowerCase() === params[0]) };
      if (text.includes('WHERE id = $1')) return { rows: users.filter((u) => u.id === params[0]) };
      throw new Error('requête inattendue : ' + text);
    },
  };
  return { db, audits };
}

const baseUser = (): FakeUser => ({
  id: USER_ID, email: 'Admin@GTV.ga', name: 'Admin', role: 'ADMIN',
  is_active: true, password_version: 0, password_hash: bcrypt.hashSync('Secret-123456', 4),
});

const svc = (db: Queryable) => createAuthService({ db, jwtSecret: SECRET, jwtExpiresIn: '1h' });

describe('authService.login', () => {
  it('connecte un utilisateur valide et ne renvoie jamais le hash', async () => {
    const { db, audits } = makeDb([baseUser()]);
    const result = await svc(db).login('admin@gtv.ga', 'Secret-123456', { ip: '127.0.0.1' });

    expect(result.user).toEqual({ id: USER_ID, email: 'Admin@GTV.ga', name: 'Admin', role: 'ADMIN' });
    expect(JSON.stringify(result)).not.toContain('password');
    const payload = jwt.verify(result.token, SECRET) as jwt.JwtPayload;
    expect(payload.sub).toBe(USER_ID);
    expect(payload.role).toBe('ADMIN');
    expect(payload.pv).toBe(0);
    expect(audits[0][1]).toBe('LOGIN_SUCCESS');
  });

  it('ignore la casse et les espaces autour de l’email', async () => {
    const { db } = makeDb([baseUser()]);
    const result = await svc(db).login('  ADMIN@gtv.GA ', 'Secret-123456');
    expect(result.user.id).toBe(USER_ID);
  });

  it('refuse un mauvais mot de passe (401) et journalise l’échec', async () => {
    const { db, audits } = makeDb([baseUser()]);
    await expect(svc(db).login('admin@gtv.ga', 'mauvais')).rejects.toMatchObject({
      status: 401, code: 'INVALID_CREDENTIALS', message: 'Identifiants incorrects',
    });
    expect(audits[0][1]).toBe('LOGIN_FAILED');
  });

  it('renvoie la même erreur pour un email inconnu (pas d’énumération de comptes)', async () => {
    const { db, audits } = makeDb([baseUser()]);
    await expect(svc(db).login('inconnu@gtv.ga', 'Secret-123456')).rejects.toMatchObject({
      status: 401, code: 'INVALID_CREDENTIALS', message: 'Identifiants incorrects',
    });
    expect(audits.length).toBe(0);
  });

  it('refuse un compte désactivé avec le bon mot de passe (403)', async () => {
    const { db } = makeDb([{ ...baseUser(), is_active: false }]);
    await expect(svc(db).login('admin@gtv.ga', 'Secret-123456')).rejects.toMatchObject({
      status: 403, code: 'ACCOUNT_DISABLED',
    });
  });

  it('ne révèle pas qu’un compte est désactivé si le mot de passe est faux', async () => {
    const { db } = makeDb([{ ...baseUser(), is_active: false }]);
    await expect(svc(db).login('admin@gtv.ga', 'mauvais')).rejects.toMatchObject({
      status: 401, code: 'INVALID_CREDENTIALS',
    });
  });

  it('réussit même si l’écriture dans audit_log échoue', async () => {
    const { db } = makeDb([baseUser()], { auditFails: true });
    const result = await svc(db).login('admin@gtv.ga', 'Secret-123456');
    expect(result.user.id).toBe(USER_ID);
  });
});

describe('authService.authenticate', () => {
  const tokenFor = (claims: object = { role: 'ADMIN', pv: 0 }, opts: jwt.SignOptions = {}) =>
    jwt.sign(claims, SECRET, { algorithm: 'HS256', subject: USER_ID, expiresIn: '1h', ...opts });

  it('accepte un token valide', async () => {
    const { db } = makeDb([baseUser()]);
    const user = await svc(db).authenticate(tokenFor());
    expect(user.id).toBe(USER_ID);
  });

  it('révoque la session après un changement de mot de passe (password_version)', async () => {
    const { db } = makeDb([{ ...baseUser(), password_version: 1 }]);
    await expect(svc(db).authenticate(tokenFor())).rejects.toMatchObject({ status: 401, code: 'SESSION_REVOKED' });
  });

  it('révoque la session d’un compte désactivé', async () => {
    const { db } = makeDb([{ ...baseUser(), is_active: false }]);
    await expect(svc(db).authenticate(tokenFor())).rejects.toMatchObject({ status: 401, code: 'SESSION_REVOKED' });
  });

  it('rejette un token signé avec une autre clé', async () => {
    const { db } = makeDb([baseUser()]);
    const forged = jwt.sign({ role: 'ADMIN', pv: 0 }, 'y'.repeat(48), { subject: USER_ID });
    await expect(svc(db).authenticate(forged)).rejects.toMatchObject({ status: 401, code: 'INVALID_TOKEN' });
  });

  it('rejette un token expiré avec un code dédié', async () => {
    const { db } = makeDb([baseUser()]);
    await expect(svc(db).authenticate(tokenFor({ role: 'ADMIN', pv: 0 }, { expiresIn: -10 })))
      .rejects.toMatchObject({ status: 401, code: 'TOKEN_EXPIRED' });
  });

  it('rejette un token dont le sujet n’est pas un UUID', async () => {
    const { db } = makeDb([baseUser()]);
    const bad = jwt.sign({ role: 'ADMIN', pv: 0 }, SECRET, { subject: "1' OR '1'='1" });
    await expect(svc(db).authenticate(bad)).rejects.toMatchObject({ status: 401, code: 'INVALID_TOKEN' });
  });
});
