// =============================================================================
// GTV Media Sales — Configuration d'environnement (validée au démarrage)
// =============================================================================

import 'dotenv/config';

export interface AppEnv {
  nodeEnv: string;
  port: number;
  jwtSecret: string;
  jwtExpiresIn: string;
  /** true si le serveur est derrière un reverse proxy (nginx, load balancer) */
  trustProxy: boolean;
}

export function loadEnv(source: NodeJS.ProcessEnv = process.env): AppEnv {
  const jwtSecret = source.JWT_SECRET?.trim();
  if (!jwtSecret) {
    throw new Error('Variable d\'environnement manquante : JWT_SECRET (voir backend/.env.example)');
  }
  if (jwtSecret.length < 32) {
    throw new Error('JWT_SECRET trop court : 32 caractères minimum (64 recommandés)');
  }

  return {
    nodeEnv: source.NODE_ENV ?? 'development',
    port: Number(source.PORT) || 3000,
    jwtSecret,
    jwtExpiresIn: source.JWT_EXPIRES_IN?.trim() || '8h',
    trustProxy: source.TRUST_PROXY === 'true',
  };
}
