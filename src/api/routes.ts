import { Router } from 'express';
import type { Pool } from 'pg';

export function buildRouter(db: Pool): Router {
  const router = Router();

  router.get('/health', (_req, res) => {
    res.json({ status: 'ok' });
  });

  return router;
}
