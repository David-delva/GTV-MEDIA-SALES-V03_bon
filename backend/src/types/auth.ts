// Types d'authentification partagés avec l'API (miroir de frontend/src/types/auth.ts)

export type UserRole = 'ADMIN' | 'COMMERCIAL' | 'VIEWER';

export interface AuthUser {
  id: string;
  email: string;
  name: string;
  role: UserRole;
}
