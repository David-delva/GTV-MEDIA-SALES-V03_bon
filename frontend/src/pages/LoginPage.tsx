// =============================================================================
// GTV Media Sales — Page : LoginPage
// Formulaire de connexion minimal. Envoie POST {VITE_API_URL}/auth/login directement
// au backend Django (aucun proxy Vite) ; la session et le CSRF sont des cookies Django.
// =============================================================================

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
    <div className="relative min-h-screen overflow-hidden bg-[#00338D]">
      <div className="absolute inset-0 opacity-25" aria-hidden="true">
        <div className="absolute -right-40 -top-48 h-[520px] w-[520px] rounded-full border-[80px] border-[#fcd116]/20" />
        <div className="absolute -bottom-52 -left-36 h-[520px] w-[520px] rounded-full border-[90px] border-[#009a44]/20" />
      </div>

      <div className="relative grid min-h-screen lg:grid-cols-[1.08fr_0.92fr]">
        <section className="relative hidden flex-col justify-between overflow-hidden p-12 text-white lg:flex">
          <img
            src="/images/news-studio.jpg"
            alt=""
            aria-hidden="true"
            className="absolute inset-0 h-full w-full object-cover"
          />
          <div className="absolute inset-0 bg-gradient-to-br from-[#00338D]/90 via-[#0055B8]/75 to-[#00338D]/90" />
          <div className="relative z-10 flex h-full flex-col justify-between">
            <GtvLogo />
            <div className="max-w-xl pb-10">
              <p className="mb-5 text-xs font-bold uppercase tracking-[0.22em] text-[#fcd116]">Plateforme commerciale</p>
              <h1 className="text-5xl font-bold leading-[1.08] tracking-tight">
                Chaque campagne,<br />
                une décision éclairée.
              </h1>
              <p className="mt-6 max-w-md text-base leading-7 text-white/75">
                Scoragez les opportunités, simulez le budget et préparez vos propositions média depuis un espace unique.
              </p>
            </div>
            <div className="flex items-center justify-between gap-4 text-xs text-white/60">
              <p>Gabon Télévisions — GTV Media Sales</p>
              <a className="font-semibold text-white/80 hover:text-white hover:underline" href="/images/credits.html">
                Crédits photos
              </a>
            </div>
          </div>
        </section>

        <main className="flex items-center justify-center bg-[#f7f9fc] px-6 py-12">
          <div className="w-full max-w-[420px]">
            <div className="mb-8 lg:hidden"><GtvLogo /></div>
            <div className="mb-7">
              <p className="mb-2 text-xs font-bold uppercase tracking-[0.18em] text-[#009a44]">Connexion sécurisée</p>
              <h2 className="text-3xl font-bold tracking-tight text-slate-900">Bienvenue</h2>
              <p className="mt-2 text-sm text-slate-500">Administrateurs, commerciaux et direction : connectez-vous avec votre compte GTV. Votre accès dépend de votre rôle.</p>
            </div>

            <form onSubmit={handleSubmit} className="surface-card space-y-5 p-6 sm:p-8" noValidate>
              <div>
                <label htmlFor="email" className="mb-2 block text-xs font-bold uppercase tracking-wide text-slate-600">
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
                <label htmlFor="password" className="mb-2 block text-xs font-bold uppercase tracking-wide text-slate-600">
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
                className="flex h-11 w-full items-center justify-center rounded-lg bg-[#0055B8] px-4 text-sm font-bold text-white shadow-[0_8px_20px_rgba(0,85,184,0.18)] transition hover:bg-[#00338D] disabled:cursor-not-allowed disabled:opacity-60"
              >
                {loading ? 'Connexion…' : 'Se connecter'}
              </button>
            </form>
          </div>
        </main>
      </div>
    </div>
  );
}
