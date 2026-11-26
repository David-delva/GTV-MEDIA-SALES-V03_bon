// =============================================================================
// GTV Media Sales — Connexion PostgreSQL (pool partagé)
// =============================================================================

import 'dotenv/config';
import { Pool } from 'pg';

export const db = new Pool({
  host:     process.env.DB_HOST     || 'localhost',
  port:     Number(process.env.DB_PORT) || 5432,
  database: process.env.DB_NAME     || 'gtv_media_sales',
  user:     process.env.DB_USER,
  password: process.env.DB_PASSWORD,
  max: 10,
  idleTimeoutMillis: 30_000,
  connectionTimeoutMillis: 5_000,
});

// Sans ce listener, une coupure réseau sur un client inactif ferait planter le process.
db.on('error', (err) => {
  console.error('[db] Erreur sur un client inactif du pool :', err.message);
});

/** Vérifie que la base répond. Lève une erreur explicite sinon. */
export async function checkDatabaseConnection(pool: Pool = db): Promise<void> {
  try {
    await pool.query('SELECT 1');
  } catch (err) {
    const reason = err instanceof Error ? err.message : String(err);
    throw new Error(`Connexion à PostgreSQL impossible (${reason}). Vérifiez DB_HOST, DB_PORT, DB_NAME, DB_USER et DB_PASSWORD dans backend/.env`);
  }
}
