import { useCallback, useEffect, useState } from 'react';
import { Alert, Field, Loading } from '../sales/SalesUi';
import { Avatar } from '../ui/ListKit';
import { MemberStatus } from '../portal/PortalAccount';
import { clientPortalUsersApi } from '../../services/salesApi';
import type { PortalMemberDto } from '../../services/salesApi';
import { errorMessage, fdatetime } from '../../utils/salesFormat';

/** Fiche client, onglet « Accès espace client » : LE compte de l'entreprise.
 *  Une entreprise = un compte ; une adresse e-mail = un compte = une entreprise. */
export function ClientPortalUsers({ clientId, clientEmail, canWrite }: { clientId: string; clientEmail: string | null; canWrite: boolean }) {
  const [users, setUsers] = useState<PortalMemberDto[] | null>(null);
  const [email, setEmail] = useState('');
  const [fullName, setFullName] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => clientPortalUsersApi.list(clientId).then(({ data }) => setUsers(data)), [clientId]);

  useEffect(() => { load().catch((err) => setError(errorMessage(err, 'Chargement impossible.'))); }, [load]);

  const act = async (action: () => Promise<string>) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      setNotice(await action());
      await load();
    } catch (err) {
      setError(errorMessage(err, 'Action impossible.'));
    } finally {
      setBusy(false);
    }
  };

  const account = users?.find((u) => u.status !== 'REVOKED') ?? null;
  const history = users?.filter((u) => u.status === 'REVOKED') ?? [];

  return (
    <div className="space-y-4 animate-fade-in">
      {error && <Alert>{error}</Alert>}
      {notice && <Alert kind="success">{notice}</Alert>}

      <section className="surface-card overflow-hidden">
        <header className="border-b border-slate-100 px-5 py-4">
          <h2 className="text-sm font-semibold text-slate-900">Compte de l’espace client</h2>
          <p className="mt-0.5 text-xs text-slate-500">
            Une entreprise dispose d’un seul compte, rattaché à une seule adresse e-mail ; une adresse ne peut servir qu’à une entreprise.
            Le compte est distinct des comptes GTV (mot de passe, code de vérification sur un nouvel appareil).
          </p>
        </header>

        {!users ? <div className="p-5"><Loading /></div> : account ? (
          <div className="flex flex-wrap items-center gap-3 px-5 py-4">
            <Avatar name={account.fullName || account.email} size="md" />
            <span className="min-w-0 flex-1">
              <span className="block truncate text-sm font-semibold text-slate-800">{account.fullName || account.email}</span>
              <span className="block truncate text-xs text-slate-500">
                {account.email}
                {' · '}
                {account.lastLoginAt ? `dernière connexion ${fdatetime(account.lastLoginAt)}` : `invité le ${fdatetime(account.invitedAt)}`}
              </span>
            </span>
            <MemberStatus status={account.status} />
            {canWrite && (
              <span className="flex flex-wrap gap-1.5">
                {account.status === 'INVITED' ? (
                  <button type="button" className="btn-secondary !py-1 text-xs" disabled={busy}
                    onClick={() => void act(async () => { await clientPortalUsersApi.resend(clientId, account.id); return `Invitation renvoyée à ${account.email}.`; })}>
                    Renvoyer l’invitation
                  </button>
                ) : (
                  <button type="button" className="btn-secondary !py-1 text-xs" disabled={busy}
                    onClick={() => void act(async () => {
                      const { data } = await clientPortalUsersApi.disconnect(clientId, account.id);
                      return `${account.fullName || account.email} est déconnecté(e) partout (${data.closed} session(s)) ; un code sera redemandé.`;
                    })}>
                    Déconnecter
                  </button>
                )}
                <button type="button" className="btn-secondary !py-1 text-xs text-danger-700" disabled={busy}
                  onClick={() => {
                    if (!window.confirm(`Retirer le compte ${account.email} ? L’entreprise pourra recevoir un autre compte, et cette adresse être rattachée à une autre entreprise.`)) return;
                    void act(async () => { await clientPortalUsersApi.revoke(clientId, account.id); return 'Compte retiré : vous pouvez en ouvrir un autre.'; });
                  }}>
                  Retirer le compte
                </button>
              </span>
            )}
          </div>
        ) : canWrite ? (
          <form className="grid gap-3 bg-slate-50/60 px-5 py-4 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] sm:items-end"
            onSubmit={(e) => {
              e.preventDefault();
              const target = email.trim();
              void act(async () => {
                await clientPortalUsersApi.invite(clientId, target, fullName.trim());
                setEmail('');
                setFullName('');
                return `Compte ouvert : invitation envoyée à ${target} (lien d’activation valable 72 h).`;
              });
            }}>
            <Field label="Adresse e-mail du compte">
              <input type="email" required autoCapitalize="none" autoCorrect="off" spellCheck={false} value={email}
                onChange={(e) => setEmail(e.target.value)} className="form-control" placeholder="contact@entreprise.ga" />
            </Field>
            <Field label="Nom (facultatif)">
              <input maxLength={150} value={fullName} onChange={(e) => setFullName(e.target.value)} className="form-control" />
            </Field>
            <button type="submit" className="btn-primary" disabled={busy}>Ouvrir le compte</button>
            {clientEmail && (
              <p className="text-xs text-slate-500 sm:col-span-3">
                E-mail de la fiche :{' '}
                <button type="button" className="font-semibold text-brand-600 hover:underline" onClick={() => setEmail(clientEmail)}>{clientEmail}</button>
              </p>
            )}
          </form>
        ) : (
          <p className="p-5 text-sm text-slate-500">Cette entreprise n’a pas encore de compte sur l’espace client.</p>
        )}
      </section>

      {history.length > 0 && (
        <section className="surface-card overflow-hidden">
          <header className="border-b border-slate-100 px-5 py-3">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Anciens comptes</h3>
          </header>
          <ul className="divide-y divide-slate-100">
            {history.map((u) => (
              <li key={u.id} className="flex flex-wrap items-center gap-3 px-5 py-2.5 opacity-70">
                <span className="min-w-0 flex-1 truncate text-sm text-slate-700">{u.fullName ? `${u.fullName} · ` : ''}{u.email}</span>
                <span className="text-xs text-slate-500">retiré le {fdatetime(u.revokedAt)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
