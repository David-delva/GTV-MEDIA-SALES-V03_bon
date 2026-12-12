import React, { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { GtvLogo } from '../components/ui/AppShell';
import { Alert } from '../components/sales/SalesUi';
import { portalApi } from '../services/salesApi';
import { errorMessage } from '../utils/salesFormat';

const BENEFITS = [
  ['01', 'Vos devis', 'Consultez et acceptez vos propositions en ligne.'],
  ['02', 'Factures & reçus', 'Téléchargez vos pièces et déclarez vos paiements.'],
  ['03', 'Votre commercial', 'Échangez directement avec l’équipe de la régie.'],
] as const;

function PortalFrame({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col bg-white">
      <div className="gtv-tricolor-bar" />
      <div className="flex flex-1 flex-col lg:flex-row">
        {/* ── Panneau éditorial ── */}
        <aside className="relative hidden overflow-hidden bg-navy text-white lg:flex lg:w-[48%] lg:flex-col lg:justify-between lg:p-12 xl:p-14">
          <img src="/images/login_page.jpg" alt="" aria-hidden="true"
            className="hero-photo absolute inset-0 h-full w-full object-cover opacity-85" />
          <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-navy via-navy/75 to-navy/40" aria-hidden="true" />

          <Link to="/" aria-label="Accueil GTV Media Sales" className="relative z-10 self-start animate-fade-in"><GtvLogo /></Link>

          <div className="relative z-10 max-w-md">
            <p className="mb-4 flex items-center gap-3 text-xs font-medium uppercase tracking-[0.08em] text-gtv-yellow animate-fade-in delay-75">
              <span className="h-px w-8 bg-gtv-yellow" aria-hidden="true" />
              Espace annonceurs
            </p>
            <h2 className="text-[2.5rem] font-semibold leading-[1.1] tracking-tight text-white animate-fade-in delay-100">
              Votre campagne,<br />suivie de près.
            </h2>
            <ol className="mt-9 space-y-5 stagger">
              {BENEFITS.map(([n, title, text]) => (
                <li key={n} className="flex gap-4 border-t border-white/15 pt-4">
                  <span className="font-mono text-xs text-gtv-yellow">{n}</span>
                  <span>
                    <span className="block text-sm font-medium text-white">{title}</span>
                    <span className="mt-0.5 block text-xs leading-5 text-white/65">{text}</span>
                  </span>
                </li>
              ))}
            </ol>
          </div>

          <p className="relative z-10 text-xs text-white/50">Gabon Télévisions — Régie publicitaire</p>
        </aside>

        {/* ── Formulaire ── */}
        <div className="flex flex-1 flex-col">
          <header className="flex items-center justify-between px-5 py-4 sm:px-10">
            <Link to="/" aria-label="Accueil GTV Media Sales" className="lg:hidden">
              <img src="/images/Logo_GabonTV.png" alt="GTV" className="h-9 w-auto" />
            </Link>
            <Link to="/" className="ml-auto inline-flex items-center gap-1.5 text-sm text-slate-500 transition-colors hover:text-slate-900">
              <svg viewBox="0 0 16 16" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="1.8"><path d="M10 3L5 8l5 5" strokeLinecap="round" strokeLinejoin="round" /></svg>
              Retour au site
            </Link>
          </header>
          <main className="flex flex-1 items-center justify-center px-5 pb-16 pt-4 sm:px-10">
            <div className="w-full max-w-[400px] animate-fade-in">{children}</div>
          </main>
        </div>
      </div>
    </div>
  );
}

/** /espace-client/connexion : saisie de l'e-mail, envoi du lien. */
export function PortalLoginPage() {
  const [email, setEmail] = useState('');
  const [sent, setSent] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState<'password' | 'link'>('password');
  const [password, setPassword] = useState('');
  const [passwordNotice, setPasswordNotice] = useState<string | null>(null);
  const navigate = useNavigate();

  const submitPassword = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await portalApi.loginWithPassword(email.trim(), password);
      navigate('/espace-client', { replace: true });
    } catch (err) {
      setError(errorMessage(err, 'Connexion impossible.'));
    } finally {
      setBusy(false);
    }
  };

  const generatePassword = async () => {
    setError(null);
    setPasswordNotice(null);
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
      setError('Saisissez d’abord votre adresse e-mail, puis cliquez sur « Générer un mot de passe ».');
      return;
    }
    setBusy(true);
    try {
      const { data } = await portalApi.requestPassword(email.trim());
      setPassword('');
      setPasswordNotice(data.message);
    } catch (err) {
      setError(errorMessage(err, 'Impossible d’envoyer le mot de passe.'));
    } finally {
      setBusy(false);
    }
  };

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const { data } = await portalApi.requestLink(email.trim());
      setSent(data.message);
    } catch (err) {
      setError(errorMessage(err, "Impossible d'envoyer le lien."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <PortalFrame>
      <p className="mb-2 text-2xs font-semibold uppercase tracking-[0.08em] text-success-600">Espace client</p>
      <h1 className="text-[1.75rem] font-semibold leading-tight tracking-tight text-slate-900">Connexion</h1>
      <p className="mt-2 text-sm leading-relaxed text-slate-500">
        Consultez vos devis, acceptez-les en ligne, téléchargez vos factures et reçus, et échangez avec votre commercial.
      </p>
      {sent ? (
        <div className="mt-6 space-y-4">
          <Alert kind="success">{sent}</Alert>
          <p className="text-sm text-slate-600">Ouvrez l’e-mail et cliquez sur le lien : il est valable 15 minutes et ne sert qu’une fois. Pensez à vérifier les courriers indésirables.</p>
          <button type="button" className="btn-secondary w-full" onClick={() => setSent(null)}>Utiliser une autre adresse</button>
        </div>
      ) : (
        <>
          <div className="segmented mt-7 w-full" role="group" aria-label="Mode de connexion">
            {([['password', 'Mot de passe'], ['link', 'Lien par e-mail']] as const).map(([key, label]) => (
              <button key={key} type="button" className="flex-1 !py-2 !text-sm" aria-pressed={mode === key}
                onClick={() => { setMode(key); setError(null); }}>
                {label}
              </button>
            ))}
          </div>
          {mode === 'password' ? (
            <form key="password" onSubmit={submitPassword} className="mt-6 space-y-4 animate-fade-in">
              {error && <Alert>{error}</Alert>}
              {passwordNotice && <Alert kind="success">{passwordNotice}</Alert>}
              <label className="block">
                <span className="mb-1.5 block text-sm font-medium text-slate-700">Adresse e-mail connue de GTV</span>
                <input autoCapitalize="none" autoCorrect="off" spellCheck={false} type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} className="form-control !min-h-[42px]" placeholder="vous@entreprise.ga" />
              </label>
              <label className="block">
                <span className="mb-1.5 block text-sm font-medium text-slate-700">Mot de passe</span>
                <input autoCapitalize="none" autoCorrect="off" spellCheck={false} type="password" required autoComplete="current-password" maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} className="form-control !min-h-[42px]" />
              </label>
              <button type="submit" className="btn-primary !min-h-[44px] w-full" disabled={busy}>{busy ? 'Patientez…' : 'Me connecter'}</button>
              <div className="border-t border-slate-100 pt-5">
                <p className="text-sm font-medium text-slate-800">Pas encore de mot de passe, ou oublié ?</p>
                <p className="mt-1 text-xs leading-5 text-slate-500">Un mot de passe est généré et envoyé à votre adresse e-mail. Vous pourrez le changer dans votre espace client.</p>
                <button type="button" className="btn-secondary mt-3 w-full" disabled={busy} onClick={() => void generatePassword()}>Générer un mot de passe</button>
              </div>
            </form>
          ) : (
            <form key="link" onSubmit={submit} className="mt-6 space-y-4 animate-fade-in">
              {error && <Alert>{error}</Alert>}
              <label className="block">
                <span className="mb-1.5 block text-sm font-medium text-slate-700">Adresse e-mail connue de GTV</span>
                <input autoCapitalize="none" autoCorrect="off" spellCheck={false} type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} className="form-control !min-h-[42px]" placeholder="vous@entreprise.ga" />
              </label>
              <button type="submit" className="btn-primary !min-h-[44px] w-full" disabled={busy}>{busy ? 'Envoi…' : 'Recevoir mon lien de connexion'}</button>
              <p className="text-xs text-slate-500">Un lien personnel, valable 15 minutes, vous est envoyé par e-mail.</p>
            </form>
          )}
        </>
      )}
    </PortalFrame>
  );
}

/** /espace-client/connexion/:token : consomme le lien puis ouvre l'espace. */
export function PortalTokenPage() {
  const { token } = useParams<{ token: string }>();
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return; // StrictMode : le lien est à usage unique, ne pas le consommer deux fois
    started.current = true;
    portalApi.login(token!)
      .then(() => navigate('/espace-client', { replace: true }))
      .catch((err) => setError(errorMessage(err, 'Lien invalide.')));
  }, [token, navigate]);

  return (
    <PortalFrame>
      {error ? (
        <div className="space-y-4">
          <h1 className="text-[1.75rem] font-semibold tracking-tight text-slate-900">Lien non valable</h1>
          <Alert>{error}</Alert>
          <Link to="/espace-client/connexion" className="btn-primary block w-full text-center">Demander un nouveau lien</Link>
        </div>
      ) : (
        <div className="flex flex-col items-center py-10 text-center">
          <span className="mb-4 h-6 w-6 rounded-full border-2 border-slate-200 border-t-brand-600 animate-spin" aria-hidden="true" />
          <p className="text-sm text-slate-600">Connexion à votre espace client…</p>
        </div>
      )}
    </PortalFrame>
  );
}
