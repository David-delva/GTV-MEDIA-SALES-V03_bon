// =============================================================================
// Création d'un compte utilisateur (le premier ADMIN notamment).
//
//   npm run create-user -- --email admin@gtv.ga --name "Admin GTV" --role ADMIN
//
// Mot de passe : variable NEW_USER_PASSWORD, sinon un mot de passe aléatoire est
// généré et affiché UNE seule fois (jamais passé en argument : il finirait dans
// l'historique du shell).
// =============================================================================

import 'dotenv/config';
import { randomBytes } from 'node:crypto';
import bcrypt from 'bcrypt';
import { db } from '../config/database';
import { BCRYPT_COST, normalizeEmail } from '../services/authService';

const ROLES = ['ADMIN', 'COMMERCIAL', 'VIEWER'] as const;

function arg(name: string): string | undefined {
  const i = process.argv.indexOf(`--${name}`);
  return i !== -1 ? process.argv[i + 1] : undefined;
}

async function main() {
  const emailArg = arg('email');
  const name = arg('name')?.trim();
  const role = (arg('role') ?? 'COMMERCIAL').toUpperCase();

  if (!emailArg || !name) {
    throw new Error('Usage : npm run create-user -- --email <email> --name "<Nom>" [--role ADMIN|COMMERCIAL|VIEWER]');
  }
  const email = normalizeEmail(emailArg);
  if (!email.includes('@') || email.length > 150) throw new Error('Email invalide');
  if (name.length > 100) throw new Error('Nom trop long (100 caractères max)');
  if (!(ROLES as readonly string[]).includes(role)) throw new Error(`Rôle invalide : ${ROLES.join(', ')}`);

  const provided = process.env.NEW_USER_PASSWORD;
  if (provided !== undefined && (provided.length < 10 || provided.length > 128)) {
    throw new Error('NEW_USER_PASSWORD doit faire entre 10 et 128 caractères');
  }
  const password = provided ?? randomBytes(12).toString('base64url');
  const hash = await bcrypt.hash(password, BCRYPT_COST);

  const result = await db.query(
    `INSERT INTO "user" (email, name, role, password_hash)
     VALUES ($1, $2, $3, $4)
     ON CONFLICT DO NOTHING
     RETURNING id`,
    [email, name, role, hash],
  );

  if (result.rowCount === 0) throw new Error(`Un compte existe déjà avec l'email ${email}`);

  console.log(`Compte créé : ${email} (${role})`);
  if (provided === undefined) console.log(`Mot de passe généré (à noter maintenant, non récupérable) : ${password}`);
}

main()
  .catch((err) => {
    console.error(err instanceof Error ? err.message : err);
    process.exitCode = 1;
  })
  .finally(() => db.end());
