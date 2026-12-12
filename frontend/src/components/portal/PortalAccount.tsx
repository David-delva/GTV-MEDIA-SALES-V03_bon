import React, { useCallback, useEffect, useState } from 'react';
import { Alert, Field, Loading } from '../sales/SalesUi';
import { PortalHeading } from './PortalViews';
import { PortalPasswordForm } from './PortalPasswordForm';
import { PORTAL_MEMBER_STATUS, portalApi } from '../../services/salesApi';
import type { PortalAccountDto, PortalMemberDto } from '../../services/salesApi';
import { errorMessage, fdatetime } from '../../utils/salesFormat';

function Section({ title, description, actions, children }: {
  title: string; description?: string; actions?: React.ReactNode; children: React.ReactNode;
}) {
  return (
    <section className="surface-card overflow-hidden">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 px-5 py-4">
        <div>
          <h2 className="text-sm font-semibold text-slate-900">{title}</h2>
          {description && <p className="mt-0.5 text-xs text-slate-500">{description}</p>}
        </div>
        {actions}
      </header>
      <div className="p-5">{children}</div>
    </section>
  );
}

export function MemberStatus({ status }: { status: PortalMemberDto['status'] }) {
  const [label, tone] = PORTAL_MEMBER_STATUS[status];
  return <span className={`inline-flex rounded-full px-2 py-0.5 text-2xs font-semibold ${tone}`}>{label}</span>;
}

const OUTCOME_TONE: Record<string, string> = {
  SUCCESS: 'text-success-700', ACTIVATED: 'text-success-700', PASSWORD_RESET: 'text-brand-700', NEW_DEVICE: 'text-brand-700',
  BAD_PASSWORD: 'text-danger-700', LOCKED: 'text-danger-700', OTP_FAILED: 'text-warning-800', INACTIVE: 'text-danger-700',
};

/** Onglet « Mon compte » : profil, sécurité, appareils, sessions et connexions.
 *  Une entreprise = un compte : pas de collègues, l'accès se gère côté GTV. */
export function PortalAccount({ readOnly, onProfileChange }: { readOnly?: boolean; onProfileChange?: (fullName: string) => void }) {
  const [account, setAccount] = useState<PortalAccountDto | null>(null);
  const [fullName, setFullName] = useState('');
  const [phone, setPhone] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const { data } = await portalApi.account();
    setAccount(data);
    return data;
  }, []);

  useEffect(() => {
    if (readOnly) return;
    load().then((a) => { setFullName(a.profile.fullName); setPhone(a.profile.phone); })
      .catch((err) => setError(errorMessage(err, 'Chargement impossible.')));
  }, [load, readOnly]);

  const act = async (action: () => Promise<string | void>) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const message = await action();
      if (message) setNotice(message);
      await load();
    } catch (err) {
      setError(errorMessage(err, 'Action impossible.'));
    } finally {
      setBusy(false);
    }
  };

  if (readOnly) {
    return (
      <>
        <PortalHeading eyebrow="Mon compte" title="Mon compte" />
        <Alert kind="info">Aperçu administrateur : le compte de l’entreprise se gère depuis la fiche client, rubrique « Accès espace client ».</Alert>
      </>
    );
  }

  const header = <PortalHeading eyebrow="Mon compte" title="Mon compte">Le compte unique de votre entreprise : profil, sécurité et connexions. Pour changer l’adresse de connexion, contactez votre commercial GTV.</PortalHeading>;
  if (!account) return <>{header}{error ? <Alert>{error}</Alert> : <Loading />}</>;
  const others = account.sessions.filter((s) => !s.current).length;

  return (
    <>
      {header}
      {error && <Alert>{error}</Alert>}
      {notice && <Alert kind="success">{notice}</Alert>}

      <div className="grid items-start gap-5 xl:grid-cols-2">
        <Section title="Profil" description={`Identifiant de connexion : ${account.profile.email}`}>
          <form className="space-y-4" onSubmit={(e) => {
            e.preventDefault();
            void act(async () => {
              const { data } = await portalApi.updateAccount({ fullName, phone });
              onProfileChange?.(data.fullName);
              return 'Profil enregistré.';
            });
          }}>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Nom complet"><input required maxLength={150} value={fullName} onChange={(e) => setFullName(e.target.value)} className="form-control" /></Field>
              <Field label="Téléphone"><input maxLength={30} inputMode="tel" value={phone} onChange={(e) => setPhone(e.target.value)} className="form-control" /></Field>
            </div>
            <div className="flex justify-end"><button type="submit" className="btn-primary" disabled={busy}>Enregistrer</button></div>
          </form>
        </Section>

        <Section title="Mot de passe" description={account.profile.passwordChangedAt ? `Modifié le ${fdatetime(account.profile.passwordChangedAt)}` : undefined}>
          <PortalPasswordForm onChanged={() => void load()} />
        </Section>

        <Section title="Appareils de confiance" description="Ces appareils ne demandent pas de code e-mail pendant 30 jours.">
          {account.devices.length === 0 ? <p className="text-sm text-slate-500">Aucun appareil retenu : un code vous est demandé à chaque connexion.</p> : (
            <ul className="divide-y divide-slate-100">
              {account.devices.map((d) => (
                <li key={d.id} className="flex items-center justify-between gap-3 py-2.5">
                  <span className="min-w-0">
                    <span className="block truncate text-sm font-medium text-slate-800">{d.label || 'Appareil'}</span>
                    <span className="block text-xs text-slate-500">Dernière utilisation {fdatetime(d.lastUsedAt ?? d.createdAt)} · expire le {fdatetime(d.expiresAt)}</span>
                  </span>
                  <button type="button" className="btn-secondary !py-1 text-xs" disabled={busy}
                    onClick={() => void act(async () => { await portalApi.removeDevice(d.id); return 'Appareil retiré : il demandera un code à la prochaine connexion.'; })}>Retirer</button>
                </li>
              ))}
            </ul>
          )}
        </Section>

        <Section title="Sessions actives" actions={others > 0 ? (
          <button type="button" className="btn-secondary !py-1 text-xs" disabled={busy}
            onClick={() => void act(async () => { const { data } = await portalApi.closeOtherSessions(); return `${data.closed} session(s) déconnectée(s).`; })}>
            Déconnecter les autres
          </button>
        ) : undefined}>
          <ul className="divide-y divide-slate-100">
            {account.sessions.map((s) => (
              <li key={s.id} className="flex items-center justify-between gap-3 py-2.5">
                <span className="min-w-0">
                  <span className="flex items-center gap-2 text-sm font-medium text-slate-800">
                    <span className="truncate">{s.label}</span>
                    {s.current && <span className="rounded-full bg-success-50 px-2 py-0.5 text-2xs font-semibold text-success-700">Cette session</span>}
                  </span>
                  <span className="block text-xs text-slate-500">{s.company} · {s.ip ?? 'IP inconnue'} · active {fdatetime(s.lastSeenAt)}</span>
                </span>
                {!s.current && (
                  <button type="button" className="btn-secondary !py-1 text-xs" disabled={busy}
                    onClick={() => void act(async () => { await portalApi.closeSession(s.id); return 'Session déconnectée.'; })}>Déconnecter</button>
                )}
              </li>
            ))}
          </ul>
        </Section>
      </div>

      <Section title="Dernières connexions" description="Si une ligne ne vous dit rien, changez votre mot de passe.">
        {account.events.length === 0 ? <p className="text-sm text-slate-500">Aucun évènement.</p> : (
          <ul className="divide-y divide-slate-100 text-sm">
            {account.events.map((e, i) => (
              <li key={i} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <span className={`font-medium ${OUTCOME_TONE[e.outcome] ?? 'text-slate-700'}`}>{e.label}</span>
                <span className="whitespace-nowrap text-xs text-slate-500">{e.device} · {e.ip ?? '—'} · {fdatetime(e.createdAt)}</span>
              </li>
            ))}
          </ul>
        )}
      </Section>
    </>
  );
}
