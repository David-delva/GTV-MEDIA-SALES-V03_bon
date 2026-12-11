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

const FEATURES = [
  ['01', 'Tableau de bord analytique', 'Chiffre facturé, encaissé, impayés : la situation de la régie en un coup d’œil.'],
  ['02', 'Devis & factures PDF', 'Du plan média au document signé, sans ressaisie.'],
  ['03', 'Gestion clients & CRM', 'Historique, relances et commandes réunis par annonceur.'],
] as const;

export function LoginPage() {
  const { login, isAuthenticated, user } = useAuthStore();
  const navigate = useNavigate();
  const [email, setEmail]       = useState('');
  const [password, setPassword] = useState('');
  const [error, setError]       = useState<string | null>(null);
  const [loading, setLoading]   = useState(false);
  const [showPwd, setShowPwd]   = useState(false);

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
    <div className="flex min-h-screen flex-col bg-white">
      <div className="gtv-tricolor-bar" />

      <div className="flex flex-1 flex-col lg:flex-row">
        {/* ── Panneau éditorial ─────────────────────────────────────────── */}
        <aside className="relative hidden overflow-hidden bg-navy text-white lg:flex lg:w-[54%] lg:flex-col lg:justify-between lg:p-12 xl:p-16">
          <img
            src="/images/Gabon-TV.jpg"
            alt=""
            aria-hidden="true"
            className="hero-photo absolute inset-0 h-full w-full object-cover object-[35%_50%] opacity-90"
          />
          <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-navy/95 via-navy/60 to-navy/35" aria-hidden="true" />

          <div className="relative z-10 animate-fade-in">
            <GtvLogo />
          </div>

          <div className="relative z-10 max-w-xl">
            <p className="mb-5 flex items-center gap-3 text-xs font-medium uppercase tracking-[0.08em] text-gtv-yellow animate-fade-in delay-75">
              <span className="h-px w-8 bg-gtv-yellow" aria-hidden="true" />
              Régie publicitaire
            </p>
            <h1 className="text-4xl font-semibold leading-[1.1] tracking-tight !text-white xl:text-[3.25rem] animate-fade-in delay-100">
              Chaque campagne,<br />une décision éclairée.
            </h1>
            <p className="mt-5 max-w-md text-base leading-7 text-white/70 animate-fade-in delay-150">
              Scorez les opportunités, simulez le budget et préparez vos propositions média depuis un espace unique.
            </p>

            <ol className="mt-10 grid gap-px overflow-hidden rounded-lg border border-white/10 bg-white/10 stagger">
              {FEATURES.map(([n, title, text]) => (
                <li key={n} className="flex gap-4 bg-navy/80 px-5 py-4">
                  <span className="font-mono text-xs text-gtv-yellow">{n}</span>
                  <span>
                    <span className="block text-sm font-medium text-white">{title}</span>
                    <span className="mt-0.5 block text-xs leading-5 text-white/55">{text}</span>
                  </span>
                </li>
              ))}
            </ol>
          </div>

          <div className="relative z-10 flex items-center justify-between text-xs text-white/45">
            <span>Gabon Télévisions — GTV Media Sales</span>
            <a className="text-white/60 transition-colors hover:text-white" href="/images/credits.html">
              Crédits photos
            </a>
          </div>
        </aside>

        {/* ── Formulaire ────────────────────────────────────────────────── */}
        <main className="flex flex-1 flex-col items-center justify-center px-5 py-12 sm:px-10">
          <div className="mb-10 lg:hidden animate-fade-in">
            <div className="flex items-center gap-3">
              <img src="/images/Logo_GabonTV.png" alt="GTV" className="h-10 w-auto" />
              <div>
                <div className="text-base font-semibold text-slate-900">GTV Media Sales</div>
                <div className="text-2xs text-slate-500">Gabon Télévisions</div>
              </div>
            </div>
          </div>

          <div className="w-full max-w-[380px]">
            <div className="mb-8">
              <p className="mb-2 text-2xs font-semibold uppercase tracking-[0.08em] text-success-600 animate-fade-in">
                Espace commercial
              </p>
              <h2 className="text-[1.75rem] font-semibold leading-tight tracking-tight text-slate-900 animate-fade-in delay-50">
                Connexion
              </h2>
              <p className="mt-2 text-sm leading-relaxed text-slate-500 animate-fade-in delay-100">
                Utilisez votre compte GTV. Votre accès dépend de votre rôle.
              </p>
            </div>

            <div className="animate-fade-in delay-150">
              <form onSubmit={handleSubmit} className="space-y-5" noValidate>
                <div>
                  <label htmlFor="email" className="mb-1.5 block text-sm font-medium text-slate-700">
                    Adresse e-mail
                  </label>
                  <input
                    id="email"
                    type="email"
                    autoComplete="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    className="form-control !min-h-[42px]"
                    placeholder="prenom.nom@gtv.ga"
                  />
                </div>

                <div>
                  <label htmlFor="password" className="mb-1.5 block text-sm font-medium text-slate-700">
                    Mot de passe
                  </label>
                  <div className="relative">
                    <input
                      id="password"
                      type={showPwd ? 'text' : 'password'}
                      autoComplete="current-password"
                      required
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      className="form-control !min-h-[42px] pr-10"
                      placeholder="••••••••"
                    />
                    <button
                      type="button"
                      onClick={() => setShowPwd((v) => !v)}
                      aria-label={showPwd ? 'Masquer' : 'Afficher'}
                      className="absolute right-2 top-1/2 grid h-8 w-8 -translate-y-1/2 place-items-center rounded-md text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700"
                    >
                      {showPwd ? (
                        <svg viewBox="0 0 20 20" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.8">
                          <path d="M13.875 18.825A10.05 10.05 0 0110 19c-4.478 0-8.268-2.943-9.543-7a9.97 9.97 0 011.563-3.029m5.858.908a3 3 0 114.243 4.243M9.878 9.878l4.242 4.242M9.88 9.88l-3.29-3.29m7.532 7.532l3.29 3.29M3 3l3.59 3.59m0 0A9.953 9.953 0 0110 5c4.478 0 8.268 2.943 9.543 7a10.025 10.025 0 01-4.132 5.411m0 0L21 21" strokeLinecap="round" strokeLinejoin="round"/>
                        </svg>
                      ) : (
                        <svg viewBox="0 0 20 20" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.8">
                          <path d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"/><path d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z" strokeLinecap="round" strokeLinejoin="round"/>
                        </svg>
                      )}
                    </button>
                  </div>
                </div>

                {error && (
                  <div role="alert" className="flex items-start gap-2.5 rounded-lg border border-danger-200 bg-danger-50 px-3 py-2.5 text-sm text-danger-800 animate-slide-down">
                    <svg viewBox="0 0 20 20" className="mt-0.5 h-4 w-4 shrink-0" fill="none" stroke="currentColor" strokeWidth="2">
                      <circle cx="10" cy="10" r="8"/><path d="M10 6v5M10 14v.5" strokeLinecap="round"/>
                    </svg>
                    {error}
                  </div>
                )}

                <button
                  type="submit"
                  disabled={loading}
                  aria-busy={loading}
                  className="btn-primary !min-h-[44px] w-full"
                >
                  {loading ? (
                    <>
                      <span className="h-4 w-4 rounded-full border-2 border-white/30 border-t-white animate-spin" />
                      Connexion en cours…
                    </>
                  ) : (
                    <>
                      Se connecter
                      <svg viewBox="0 0 16 16" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2">
                        <path d="M3 8h10M9 4l4 4-4 4" strokeLinecap="round" strokeLinejoin="round"/>
                      </svg>
                    </>
                  )}
                </button>
              </form>
            </div>

            <p className="mt-8 border-t border-slate-100 pt-6 text-sm text-slate-500 animate-fade-in delay-300">
              Espace visiteur ?{' '}
              <a href="/" className="font-medium text-brand-600 hover:underline">
                Préparer une campagne
              </a>
            </p>
          </div>
        </main>
      </div>
    </div>
  );
}
