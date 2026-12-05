import React, { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { GtvLogo } from '../components/ui/AppShell';
import { Alert } from '../components/sales/SalesUi';
import { portalApi } from '../services/salesApi';
import { errorMessage } from '../utils/salesFormat';

function PortalFrame({ children }: { children: React.ReactNode }) {
  return (
    <div className="gtv-shell flex min-h-screen flex-col">
      <header className="gtv-topbar flex h-[68px] items-center px-4 sm:px-8">
        <Link to="/" aria-label="Accueil GTV Media Sales"><GtvLogo /></Link>
        <span className="ml-auto text-xs font-bold uppercase tracking-[0.16em] text-[#009A44]">Espace client</span>
      </header>
      <main className="flex flex-1 items-start justify-center px-4 py-12 sm:py-20">
        <div className="surface-card w-full max-w-md p-6 sm:p-8">{children}</div>
      </main>
    </div>
  );
}

/** /espace-client/connexion : saisie de l'e-mail, envoi du lien. */
export function PortalLoginPage() {
  const [email, setEmail] = useState('');
  const [sent, setSent] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState<'password' | 'code' | 'link'>('password');
  const [password, setPassword] = useState('');
  const [passwordNotice, setPasswordNotice] = useState<string | null>(null);
  const [code, setCode] = useState('');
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

  const submitCode = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await portalApi.loginWithCode(email.trim(), code.trim());
      navigate('/espace-client', { replace: true });
    } catch (err) {
      setError(errorMessage(err, 'Connexion impossible.'));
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
      <h1 className="text-xl font-bold text-slate-900">Accéder à votre espace client</h1>
      <p className="mt-2 text-sm text-slate-500">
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
          <div className="mt-6 grid grid-cols-3 gap-1 rounded-lg bg-slate-100 p-1 text-sm font-semibold">
            {([['password', 'Mot de passe'], ['code', 'Numéro de connexion'], ['link', 'Lien par e-mail']] as const).map(([key, label]) => (
              <button key={key} type="button" onClick={() => { setMode(key); setError(null); }}
                className={`rounded-md px-3 py-2 transition ${mode === key ? 'bg-white text-[#0055B8] shadow-sm' : 'text-slate-500'}`}>
                {label}
              </button>
            ))}
          </div>
          {mode === 'password' ? (
            <form onSubmit={submitPassword} className="mt-5 space-y-4">
              {error && <Alert>{error}</Alert>}
              {passwordNotice && <Alert kind="success">{passwordNotice}</Alert>}
              <label className="block">
                <span className="mb-1 block text-xs font-bold text-slate-600">Adresse e-mail connue de GTV</span>
                <input type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} className="form-control" placeholder="vous@entreprise.ga" />
              </label>
              <label className="block">
                <span className="mb-1 block text-xs font-bold text-slate-600">Mot de passe</span>
                <input type="password" required autoComplete="current-password" maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} className="form-control" />
              </label>
              <button type="submit" className="btn-primary w-full" disabled={busy}>{busy ? 'Patientez…' : 'Me connecter'}</button>
              <div className="rounded-lg bg-slate-50 p-3">
                <p className="text-xs font-bold text-slate-600">Gérer mon mot de passe</p>
                <p className="mt-1 text-xs text-slate-500">Pas encore de mot de passe, ou oublié ? Un mot de passe est généré et envoyé à votre adresse e-mail. Vous pourrez le changer dans votre espace client.</p>
                <button type="button" className="btn-secondary mt-2 w-full" disabled={busy} onClick={() => void generatePassword()}>Générer un mot de passe</button>
              </div>
            </form>
          ) : mode === 'code' ? (
            <form onSubmit={submitCode} className="mt-5 space-y-4">
              {error && <Alert>{error}</Alert>}
              <label className="block">
                <span className="mb-1 block text-xs font-bold text-slate-600">Adresse e-mail de votre demande</span>
                <input type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} className="form-control" placeholder="vous@entreprise.ga" />
              </label>
              <label className="block">
                <span className="mb-1 block text-xs font-bold text-slate-600">Numéro de connexion</span>
                <input required autoComplete="off" value={code} onChange={(e) => setCode(e.target.value)} className="form-control font-mono uppercase tracking-wider" placeholder="GTV-XXXX-XXXX" />
              </label>
              <button type="submit" className="btn-primary w-full" disabled={busy}>{busy ? 'Connexion…' : 'Me connecter'}</button>
              <p className="text-xs text-slate-400">Le numéro vous a été envoyé par e-mail à la soumission de votre demande de devis. Numéro perdu ? Utilisez « Lien par e-mail ».</p>
            </form>
          ) : (
            <form onSubmit={submit} className="mt-5 space-y-4">
              {error && <Alert>{error}</Alert>}
              <label className="block">
                <span className="mb-1 block text-xs font-bold text-slate-600">Adresse e-mail connue de GTV</span>
                <input type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} className="form-control" placeholder="vous@entreprise.ga" />
              </label>
              <button type="submit" className="btn-primary w-full" disabled={busy}>{busy ? 'Envoi…' : 'Recevoir mon lien de connexion'}</button>
              <p className="text-xs text-slate-400">Un lien personnel, valable 15 minutes, vous est envoyé par e-mail.</p>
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
          <h1 className="text-xl font-bold text-slate-900">Lien non valable</h1>
          <Alert>{error}</Alert>
          <Link to="/espace-client/connexion" className="btn-primary block w-full text-center">Demander un nouveau lien</Link>
        </div>
      ) : (
        <p className="py-6 text-center text-sm text-slate-500">Connexion à votre espace client…</p>
      )}
    </PortalFrame>
  );
}
