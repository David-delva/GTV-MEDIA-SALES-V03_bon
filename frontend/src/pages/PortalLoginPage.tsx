import React, { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { GtvLogo } from '../components/ui/AppShell';
import { Alert, Loading } from '../components/sales/SalesUi';
import { ApiError } from '../services/api';
import { portalApi } from '../services/salesApi';
import type { PortalLoginStep } from '../services/salesApi';
import { errorMessage } from '../utils/salesFormat';
import { PasswordStrength } from '../components/portal/PasswordStrength';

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

const INPUT = 'form-control !min-h-[42px]';
const plain = { autoCapitalize: 'none', autoCorrect: 'off', spellCheck: false } as const;

function Heading({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <>
      <p className="mb-2 text-2xs font-semibold uppercase tracking-[0.08em] text-success-600">Espace client</p>
      <h1 className="text-[1.75rem] font-semibold leading-tight tracking-tight text-slate-900">{title}</h1>
      {children && <p className="mt-2 text-sm leading-relaxed text-slate-500">{children}</p>}
    </>
  );
}

/** Six cases pour le code reçu par e-mail ; le collage d'un code complet est accepté. */
function OtpInput({ value, onChange, disabled }: { value: string; onChange: (v: string) => void; disabled?: boolean }) {
  const refs = useRef<Array<HTMLInputElement | null>>([]);
  const digits = value.padEnd(6, ' ').slice(0, 6).split('');
  const set = (index: number, raw: string) => {
    const clean = raw.replace(/\D/g, '');
    if (clean.length > 1) {
      onChange(clean.slice(0, 6));
      refs.current[Math.min(clean.length, 6) - 1]?.focus();
      return;
    }
    const next = digits.map((d, i) => (i === index ? clean || ' ' : d)).join('').replace(/\s+$/, '');
    onChange(next.replace(/ /g, ''));
    if (clean && index < 5) refs.current[index + 1]?.focus();
  };
  return (
    <div className="flex justify-between gap-2" role="group" aria-label="Code à 6 chiffres">
      {digits.map((d, i) => (
        <input key={i} ref={(el) => { refs.current[i] = el; }} inputMode="numeric" autoComplete={i === 0 ? 'one-time-code' : 'off'}
          aria-label={`Chiffre ${i + 1}`} maxLength={6} disabled={disabled} value={d.trim()} autoFocus={i === 0}
          onChange={(e) => set(i, e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Backspace' && !d.trim() && i > 0) refs.current[i - 1]?.focus(); }}
          className="form-control !h-12 !w-11 !px-0 text-center font-mono text-lg font-semibold sm:!w-12" />
      ))}
    </div>
  );
}

/** Où aller une fois connecté : la page demandée (lien d'un e-mail) ou l'accueil de l'espace. */
function destination(step: PortalLoginStep, fallback = '/espace-client'): string {
  const next = step.next ?? '';
  if (next.includes('//')) return fallback;
  return next.startsWith('/espace-client') || next === '/campagne' ? next : fallback;
}

type Stage = 'credentials' | 'otp' | 'forgot';

/** /espace-client/connexion : e-mail + mot de passe, puis code e-mail ; ouvre l'entreprise du compte. */
export function PortalLoginPage() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const next = params.get('next') ?? '';
  const [stage, setStage] = useState<Stage>('credentials');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [remember, setRemember] = useState(true);
  const [masked, setMasked] = useState('');
  const [cooldown, setCooldown] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (cooldown <= 0) return;
    const timer = window.setTimeout(() => setCooldown((c) => c - 1), 1000);
    return () => window.clearTimeout(timer);
  }, [cooldown]);

  const advance = (step: PortalLoginStep) => {
    setError(null);
    if (step.step === 'done') navigate(destination(step), { replace: true });
    else { setMasked(step.email ?? ''); setCode(''); setCooldown(60); setStage('otp'); }
  };

  const run = async (action: () => Promise<void>, fallback: string) => {
    setBusy(true);
    setError(null);
    try { await action(); } catch (err) {
      setError(errorMessage(err, fallback));
      if (err instanceof ApiError && err.code === 'LOGIN_EXPIRED') { setStage('credentials'); setPassword(''); }
    } finally { setBusy(false); }
  };

  const submitCredentials = (event: React.FormEvent) => {
    event.preventDefault();
    void run(async () => advance((await portalApi.login(email.trim(), password, next)).data), 'Connexion impossible.');
  };

  const submitCode = (value = code) => {
    if (value.length !== 6 || busy) return;
    void run(async () => advance((await portalApi.verifyOtp(value, remember)).data), 'Code refusé.');
  };

  const resend = () => void run(async () => {
    await portalApi.resendOtp();
    setNotice('Un nouveau code vient de vous être envoyé.');
    setCooldown(60);
  }, 'Envoi impossible.');

  const submitForgot = (event: React.FormEvent) => {
    event.preventDefault();
    void run(async () => {
      const { data } = await portalApi.forgotPassword(email.trim());
      setNotice(data.message);
      setStage('credentials');
    }, 'Envoi impossible.');
  };

  return (
    <PortalFrame>
      {stage === 'credentials' && (
        <>
          <Heading title="Connexion">Accédez à vos devis, factures, paiements et à vos échanges avec votre commercial.</Heading>
          {next && <p className="mt-4 rounded-md bg-brand-50 px-3 py-2 text-xs font-medium text-brand-800">
            {next === '/campagne'
              ? 'Connectez-vous : votre sélection est conservée et votre demande partira depuis votre compte.'
              : 'Connectez-vous pour ouvrir le document demandé.'}
          </p>}
          <form onSubmit={submitCredentials} className="mt-6 space-y-4">
            {error && <Alert>{error}</Alert>}
            {notice && <Alert kind="success">{notice}</Alert>}
            <label className="block">
              <span className="mb-1.5 block text-sm font-medium text-slate-700">Adresse e-mail</span>
              <input {...plain} type="email" required autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} className={INPUT} placeholder="vous@entreprise.ga" />
            </label>
            <label className="block">
              <span className="mb-1.5 flex items-center justify-between text-sm font-medium text-slate-700">
                Mot de passe
                <button type="button" className="text-xs font-semibold text-brand-600 hover:underline" onClick={() => { setStage('forgot'); setError(null); setNotice(null); }}>Mot de passe oublié ?</button>
              </span>
              <input {...plain} type="password" required autoComplete="current-password" maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} className={INPUT} />
            </label>
            <button type="submit" className="btn-primary !min-h-[44px] w-full" disabled={busy}>{busy ? 'Vérification…' : 'Continuer'}</button>
          </form>
          <p className="mt-6 border-t border-slate-100 pt-5 text-xs leading-5 text-slate-500">
            Pas encore d’accès ? Votre commercial GTV vous envoie une invitation par e-mail.
            Chaque entreprise dispose d’un compte unique, rattaché à une seule adresse e-mail.
          </p>
        </>
      )}

      {stage === 'otp' && (
        <>
          <Heading title="Vérification">Pour protéger votre compte, saisissez le code à 6 chiffres envoyé à <strong className="text-slate-700">{masked}</strong>. Il est valable 10 minutes.</Heading>
          <form onSubmit={(e) => { e.preventDefault(); submitCode(); }} className="mt-6 space-y-4">
            {error && <Alert>{error}</Alert>}
            {notice && <Alert kind="success">{notice}</Alert>}
            <OtpInput value={code} disabled={busy} onChange={(v) => { setCode(v); if (v.length === 6) submitCode(v); }} />
            <label className="flex items-start gap-2 text-sm text-slate-700">
              <input type="checkbox" className="mt-0.5" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
              <span>Se souvenir de cet appareil pendant 30 jours<span className="block text-xs text-slate-500">À ne pas cocher sur un ordinateur partagé.</span></span>
            </label>
            <button type="submit" className="btn-primary !min-h-[44px] w-full" disabled={busy || code.length !== 6}>{busy ? 'Vérification…' : 'Valider le code'}</button>
            <div className="flex items-center justify-between text-xs">
              <button type="button" className="font-semibold text-slate-500 hover:text-slate-800" onClick={() => { setStage('credentials'); setError(null); setNotice(null); }}>← Retour</button>
              <button type="button" className="font-semibold text-brand-600 hover:underline disabled:text-slate-400 disabled:no-underline" disabled={busy || cooldown > 0} onClick={resend}>
                {cooldown > 0 ? `Renvoyer le code (${cooldown} s)` : 'Renvoyer le code'}
              </button>
            </div>
          </form>
        </>
      )}

      {stage === 'forgot' && (
        <>
          <Heading title="Mot de passe oublié">Indiquez votre adresse e-mail : si elle a un accès, vous recevrez un lien pour choisir un nouveau mot de passe (valable 1 heure).</Heading>
          <form onSubmit={submitForgot} className="mt-6 space-y-4">
            {error && <Alert>{error}</Alert>}
            <label className="block">
              <span className="mb-1.5 block text-sm font-medium text-slate-700">Adresse e-mail</span>
              <input {...plain} type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} className={INPUT} />
            </label>
            <button type="submit" className="btn-primary !min-h-[44px] w-full" disabled={busy}>{busy ? 'Envoi…' : 'Recevoir le lien'}</button>
            <button type="button" className="btn-secondary w-full" onClick={() => { setStage('credentials'); setError(null); }}>Retour à la connexion</button>
          </form>
        </>
      )}
    </PortalFrame>
  );
}

/** Formulaire « nouveau mot de passe » partagé par l'activation et la réinitialisation. */
function NewPasswordForm({ busy, error, withName, initialName, submitLabel, onSubmit }: {
  busy: boolean; error: string | null; withName?: boolean; initialName?: string; submitLabel: string;
  onSubmit: (password: string, fullName: string) => void;
}) {
  const [fullName, setFullName] = useState(initialName ?? '');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const mismatch = confirm.length > 0 && confirm !== password;
  return (
    <form className="mt-6 space-y-4" onSubmit={(e) => { e.preventDefault(); if (!mismatch) onSubmit(password, fullName.trim()); }}>
      {error && <Alert>{error}</Alert>}
      {withName && (
        <label className="block">
          <span className="mb-1.5 block text-sm font-medium text-slate-700">Votre nom complet</span>
          <input required maxLength={150} autoComplete="name" value={fullName} onChange={(e) => setFullName(e.target.value)} className={INPUT} />
        </label>
      )}
      <label className="block">
        <span className="mb-1.5 block text-sm font-medium text-slate-700">Mot de passe</span>
        <input {...plain} type="password" required minLength={10} maxLength={128} autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} className={INPUT} />
        <PasswordStrength password={password} />
        <span className="mt-1 block text-2xs text-slate-500">10 caractères minimum, ni trop courant, ni uniquement des chiffres, sans votre adresse e-mail.</span>
      </label>
      <label className="block">
        <span className="mb-1.5 block text-sm font-medium text-slate-700">Confirmer le mot de passe</span>
        <input {...plain} type="password" required minLength={10} maxLength={128} autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} className={INPUT} />
        {mismatch && <span className="mt-1 block text-xs text-danger-600">Les deux saisies ne correspondent pas.</span>}
      </label>
      <button type="submit" className="btn-primary !min-h-[44px] w-full" disabled={busy || mismatch}>{busy ? 'Enregistrement…' : submitLabel}</button>
    </form>
  );
}

function InvalidLink({ message }: { message: string }) {
  return (
    <div className="space-y-4">
      <Heading title="Lien non valable" />
      <Alert>{message}</Alert>
      <p className="text-sm text-slate-600">Demandez une nouvelle invitation à votre commercial GTV, ou utilisez « Mot de passe oublié » si votre compte est déjà activé.</p>
      <Link to="/espace-client/connexion" className="btn-primary block w-full text-center">Aller à la connexion</Link>
    </div>
  );
}

/** /espace-client/activation/:token : la personne invitée choisit son mot de passe. */
export function PortalActivatePage() {
  const { token = '' } = useParams<{ token: string }>();
  const navigate = useNavigate();
  const [info, setInfo] = useState<{ email: string; fullName: string; company: string | null } | null>(null);
  const [invalid, setInvalid] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    portalApi.invitation(token).then(({ data }) => setInfo(data))
      .catch((err) => setInvalid(errorMessage(err, 'Ce lien est invalide, déjà utilisé ou expiré.')));
  }, [token]);

  const finish = (step: PortalLoginStep) => navigate(destination(step), { replace: true });

  const activate = async (password: string, fullName: string) => {
    setBusy(true);
    setError(null);
    try { finish((await portalApi.activate(token, password, fullName)).data); } catch (err) {
      setError(errorMessage(err, 'Activation impossible.'));
    } finally { setBusy(false); }
  };

  return (
    <PortalFrame>
      {invalid ? <InvalidLink message={invalid} /> : !info ? <Loading /> : (
        <>
          <Heading title="Activer mon accès">
            Bienvenue ! Vous êtes invité(e) à l’espace client de <strong className="text-slate-700">{info.company ?? 'votre entreprise'}</strong>.
            Choisissez votre mot de passe pour <strong className="text-slate-700">{info.email}</strong>.
          </Heading>
          <NewPasswordForm busy={busy} error={error} withName initialName={info.fullName} submitLabel="Activer mon accès"
            onSubmit={(password, fullName) => void activate(password, fullName)} />
        </>
      )}
    </PortalFrame>
  );
}

/** /espace-client/mot-de-passe/:token : nouveau mot de passe après « Mot de passe oublié ». */
export function PortalResetPage() {
  const { token = '' } = useParams<{ token: string }>();
  const [email, setEmail] = useState<string | null>(null);
  const [invalid, setInvalid] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    portalApi.resetInfo(token).then(({ data }) => setEmail(data.email))
      .catch((err) => setInvalid(errorMessage(err, 'Ce lien est invalide, déjà utilisé ou expiré.')));
  }, [token]);

  const reset = async (password: string) => {
    setBusy(true);
    setError(null);
    try { await portalApi.resetPassword(token, password); setDone(true); } catch (err) {
      setError(errorMessage(err, 'Modification impossible.'));
    } finally { setBusy(false); }
  };

  return (
    <PortalFrame>
      {invalid ? <InvalidLink message={invalid} /> : done ? (
        <div className="space-y-4">
          <Heading title="Mot de passe modifié" />
          <Alert kind="success">Votre nouveau mot de passe est enregistré. Par sécurité, toutes vos sessions et vos appareils de confiance ont été déconnectés.</Alert>
          <Link to="/espace-client/connexion" className="btn-primary block w-full text-center">Me connecter</Link>
        </div>
      ) : !email ? <Loading /> : (
        <>
          <Heading title="Nouveau mot de passe">Choisissez un nouveau mot de passe pour <strong className="text-slate-700">{email}</strong>.</Heading>
          <NewPasswordForm busy={busy} error={error} submitLabel="Enregistrer" onSubmit={(password) => void reset(password)} />
        </>
      )}
    </PortalFrame>
  );
}

/** Anciens liens de connexion directe (/espace-client/connexion/:token) : ils ne servent plus. */
export function PortalLegacyLinkPage() {
  return (
    <PortalFrame>
      <div className="space-y-4">
        <Heading title="Ce lien n’est plus utilisé">
          L’espace client fonctionne désormais avec un compte personnel : adresse e-mail, mot de passe et code de vérification.
        </Heading>
        <Link to="/espace-client/connexion" className="btn-primary block w-full text-center">Aller à la connexion</Link>
      </div>
    </PortalFrame>
  );
}
