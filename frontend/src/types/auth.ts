// Types d'authentification partagés avec l'API (miroir de backend/accounts/serializers.py)
// Aucun jeton : l'identité vit dans le cookie de session HttpOnly.

export type UserRole = 'ADMIN' | 'COMMERCIAL' | 'VIEWER';

export interface AuthUser {
  id: string;
  email: string;
  name: string;
  role: UserRole;
}

/** Réponse de POST /auth/login et GET /auth/me */
export interface AuthResponse {
  user: AuthUser;
}
