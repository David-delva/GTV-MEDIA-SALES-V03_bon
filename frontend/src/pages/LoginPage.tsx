import React, { useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { useAuthStore } from '../store/authStore';
import { ApiError, authApi } from '../services/api';
import { GtvLogo } from '../components/ui/AppShell';

const LOGIN_ERRORS: Record<string, string> = {
  INVALID_CREDENTIALS: 'Adresse e-mail ou mot de passe incorrect.',
  ACCOUNT_DISABLED: 'Ce compte est désactivé. Contactez un administrateur.',
  TOO_MANY_ATTEMPTS: 'Trop de tentatives. Réessayez dans quelques minutes.',
  VALIDATION_ERROR: 'Adresse e-mail ou mot de passe invalide.',
  CSRF_FAILED: 'Session de sécurité expirée. Rechargez la page et réessayez.',
};

export function LoginPage() {
  const { login, isAuthenticated, user } = useAuthStore();
  const navigate = useNavigate();
  const [email, setEmail]       = useState('');
  const [password, setPassword] = useState('');
  const [error, setError]       = useState<string | null>(null);
  const [loading, setLoading]   = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const { data } = await authApi.login(email, password);
      login(data.user);
      navigate(data.user.role === 'COMMERCIAL' ? '/projects' : '/tableau-de-bord', { replace: true });
    } catch (err: unknown) {
      setError(
        err instanceof ApiError
          ? LOGIN_ERRORS[err.code] ?? err.message
          : 'Impossible de joindre le serveur. Vérifiez que le backend Django est démarré, puis réessayez.'
      );
    } finally {
      setLoading(false);
    }
  };

  if (isAuthenticated) return <Navigate to={user?.role === 'COMMERCIAL' ? '/projects' : '/tableau-de-bord'} replace />;

  return (
    <div className="min-h-screen bg-[#f6f5f1] flex flex-col">
      {/* Barre tricolore */}
      <div className="gtv-tricolor-bar" />

      <div className="flex flex-1 flex-col lg:flex-row">
        {/* Panneau gauche — hero */}
        <div className="relative hidden lg:flex lg:w-[52%] xl:w-[55%] flex-col justify-between overflow-hidden bg-[#00338D] p-10 xl:p-14 text-white">
          <img
            src="/images/login_page.jpg"
            alt=""
            aria-hidden="true"
            className="absolute inset-0 h-full w-full object-cover opacity-30"
          />
          <div className="absolute inset-0 bg-gradient-to-br from-[#071B3A]/80 via-[#00338D]/70 to-[#0055B8]/60" />

          <div className="relative z-10">
            <GtvLogo />
          </div>

          <div className="relative z-10 max-w-lg">
            <p className="mb-4 text-xs font-bold uppercase tracking-[0.22em] text-[#FCD116]">
              Plateforme commerciale
            </p>
            <h1 className="text-4xl font-bold leading-[1.1] tracking-tight xl:text-5xl">
              Chaque campagne,<br />une décision éclairée.
            </h1>
            <p className="mt-5 text-base leading-7 text-white/70 max-w-sm">
              Scorez les opportunités, simulez le budget et préparez vos propositions média depuis un espace unique.
            </p>
          </div>

          <div className="relative z-10 flex items-center justify-between text-xs text-white/50">
            <span>Gabon Télévisions — GTV Media Sales</span>
            <a className="font-semibold text-white/70 hover:text-white hover:underline" href="/images/credits.html">
              Crédits photos
            </a>
          </div>
        </div>

        {/* Panneau droit — formulaire */}
        <div className="flex flex-1 flex-col items-center justify-center px-5 py-10 sm:px-8">
          {/* Logo mobile */}
          <div className="mb-8 lg:hidden">
            <GtvLogo />
          </div>

          <div className="w-full max-w-[400px]">
            <div className="mb-7">
              <p className="mb-1.5 text-[11px] font-bold uppercase tracking-[0.18em] text-[#009A44]">
                Connexion sécurisée
              </p>
              <h2 className="text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">Bienvenue</h2>
              <p className="mt-2 text-sm text-slate-500 leading-relaxed">
                Connectez-vous avec votre compte GTV. Votre accès dépend de votre rôle.
              </p>
            </div>

            <form onSubmit={handleSubmit} className="surface-card space-y-4 p-6 sm:p-7" noValidate>
              <div>
                <label htmlFor="email" className="mb-1.5 block text-xs font-bold uppercase tracking-wide text-slate-600">
                  Adresse e-mail
                </label>
                <input
                  id="email"
                  type="email"
                  autoComplete="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="form-control"
                  placeholder="prenom.nom@gtv.ga"
                />
              </div>

              <div>
                <label htmlFor="password" className="mb-1.5 block text-xs font-bold uppercase tracking-wide text-slate-600">
                  Mot de passe
                </label>
                <input
                  id="password"
                  type="password"
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="form-control"
                  placeholder="••••••••"
                />
              </div>

              {error && (
                <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-sm text-red-700">
                  {error}
                </p>
              )}

              <button
                type="submit"
                disabled={loading}
                aria-busy={loading}
                className="flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-[#0055B8] px-4 text-sm font-bold text-white shadow-[0_4px_14px_rgba(0,85,184,0.22)] transition hover:bg-[#00338D] disabled:cursor-not-allowed disabled:opacity-60"
              >
                {loading ? (
                  <>
                    <span className="h-4 w-4 rounded-full border-2 border-white/30 border-t-white animate-spin" />
                    Connexion…
                  </>
                ) : 'Se connecter'}
              </button>
            </form>

            <p className="mt-5 text-center text-xs text-slate-400">
              Espace visiteur ?{' '}
              <a href="/" className="font-semibold text-[#0055B8] hover:underline">
                Préparer une campagne
              </a>
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
