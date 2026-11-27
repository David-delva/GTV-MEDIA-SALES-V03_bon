// =============================================================================
// GTV Media Sales — Store Zustand : Authentification (session Django)
// Aucun jeton n'est stocké côté navigateur : la session est un cookie HttpOnly.
// L'utilisateur est restauré au démarrage via GET /auth/me (survit au refresh).
// =============================================================================

import { create } from 'zustand';
import type { AuthUser } from '../types/auth';
import { authApi, ensureCsrfCookie, setUnauthorizedHandler } from '../services/api';

/** loading : /auth/me pas encore répondu ; ready : on sait si une session existe. */
type AuthStatus = 'loading' | 'ready';

interface AuthStore {
  user: AuthUser | null;
  isAuthenticated: boolean;
  status: AuthStatus;
  /** Au démarrage : pose le cookie CSRF puis restaure la session (/auth/me). */
  init: () => Promise<void>;
  /** Après un POST /auth/login réussi. */
  login: (user: AuthUser) => void;
  /** Ferme la session côté serveur puis vide l'état local. */
  logout: () => Promise<void>;
  /** Vide l'état local sans appel réseau (session expirée : 401). */
  clear: () => void;
}

// O7 : nettoyage silencieux des anciennes clés JWT / persistance
function purgeLegacyStorage(): void {
  try {
    localStorage.removeItem('gtv_token');
    localStorage.removeItem('gtv-auth');
  } catch {
    /* localStorage indisponible : rien à nettoyer */
  }
}

export const useAuthStore = create<AuthStore>()((set, get) => ({
  user: null,
  isAuthenticated: false,
  status: 'loading',

  init: async () => {
    purgeLegacyStorage();
    try {
      await ensureCsrfCookie();
      const { data } = await authApi.me();
      set({ user: data.user, isAuthenticated: true, status: 'ready' });
    } catch {
      // 401 (pas de session) ou serveur injoignable : visiteur non connecté
      set({ user: null, isAuthenticated: false, status: 'ready' });
    }
  },

  login: (user) => set({ user, isAuthenticated: true, status: 'ready' }),

  logout: async () => {
    try {
      await authApi.logout();
    } catch {
      /* même si le serveur est injoignable, on quitte localement */
    }
    get().clear();
  },

  clear: () => set({ user: null, isAuthenticated: false }),
}));

// Session expirée/révoquée (401 sur une route protégée) : on vide l'état ;
// RequireAuth redirige alors vers /login.
setUnauthorizedHandler(() => useAuthStore.getState().clear());
