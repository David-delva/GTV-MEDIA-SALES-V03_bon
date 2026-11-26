// =============================================================================
// GTV Media Sales — Point d'entrée du serveur Express
// =============================================================================

import 'dotenv/config';
import { db, checkDatabaseConnection } from './config/database';
import { loadEnv } from './config/env';
import { createApp } from './app';

async function main() {
  const env = loadEnv();               // échoue si JWT_SECRET est absent ou trop court
  await checkDatabaseConnection();     // échoue vite si PostgreSQL est injoignable

  const app = createApp(db, env);
  const server = app.listen(env.port, () => {
    console.log(`GTV Media Sales API - port ${env.port} - base de données connectée`);
  });

  const shutdown = () => {
    server.close(() => {
      db.end().finally(() => process.exit(0));
    });
  };
  process.on('SIGINT', shutdown);
  process.on('SIGTERM', shutdown);
}

main().catch((err) => {
  console.error('Démarrage impossible :', err instanceof Error ? err.message : err);
  process.exit(1);
});
