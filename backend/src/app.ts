// =============================================================================
// GTV Media Sales — Application Express (sans écoute réseau, testable)
// =============================================================================

import express from 'express';
import type { Pool } from 'pg';
import type { AppEnv } from './config/env';
import { buildRouter } from './routes';
import { errorHandler } from './middleware/errorHandler';

export function createApp(db: Pool, env: AppEnv) {
  const app = express();
  app.disable('x-powered-by');
  if (env.trustProxy) app.set('trust proxy', 1); // req.ip fiable derrière un reverse proxy

  app.use(express.json({ limit: '100kb' }));
  app.use('/api', buildRouter(db, env));

  // Le errorHandler DOIT être le dernier middleware (signature à 4 paramètres)
  app.use(errorHandler);

  return app;
}
