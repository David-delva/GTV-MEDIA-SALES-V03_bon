// Portefeuille clients : affichage du commercial responsable et fenêtres d'attribution.
// Utilisé par la page Clients, la fiche client et l'administration des comptes.
import { useEffect, useState, type FormEvent } from 'react';
import { clientsApi, type AccountManagerDto, type AccountManagerRef, type ClientAssignmentDto, type PortfolioStatDto } from '../../services/api';
import { useAuthStore } from '../../store/authStore';
import { errorMessage, fcfa, fdate, fdatetime } from '../../utils/salesFormat';
import { Alert, Field } from '../sales/SalesUi';
import { Avatar } from '../ui/ListKit';
import { Modal } from '../ui/Modal';

/** Charge une fois la liste des responsables possibles. */
export function useAccountManagers(enabled = true) {
  const [managers, setManagers] = useState<AccountManagerDto[]>([]);
  const reload = () => clientsApi.accountManagers().then(({ data }) => setManagers(data)).catch(() => undefined);
  useEffect(() => { if (enabled) void reload(); }, [enabled]); // eslint-disable-line react-hooks/exhaustive-deps
  return { managers, reload };
}

/** Pastille « responsable » : avatar + nom, ou mention « Sans responsable ». */
export function ManagerChip({ manager, me }: { manager: AccountManagerRef | null; me?: string }) {
  if (!manager) return <span className="text-xs font-medium text-warning-700">Sans responsable</span>;
  return (
    <span className="inline-flex min-w-0 items-center gap-2">
      <Avatar name={manager.name} size="sm" />
      <span className="truncate text-sm text-slate-700">{manager.name}{manager.id === me && <span className="ml-1 text-2xs font-semibold text-brand-600">(vous)</span>}</span>
    </span>
  );
}

function ManagerSelect({ managers, value, onChange, exclude, allowNone = false }: {
  managers: AccountManagerDto[]; value: string; onChange: (id: string) => void; exclude?: string; allowNone?: boolean;
}) {
  return (
    <select required={!allowNone} value={value} onChange={(e) => onChange(e.target.value)} className="form-control">
      <option value="">{allowNone ? '— Aucun responsable —' : 'Choisir un commercial…'}</option>
      {managers.filter((m) => m.id !== exclude).map((m) => (
        <option key={m.id} value={m.id}>
          {m.name}{m.role === 'ADMIN' ? ' (admin)' : ''} · {m.clientCount} client{m.clientCount > 1 ? 's' : ''}
        </option>
      ))}
    </select>
  );
}

/** ADMIN : attribuer un ou plusieurs clients à un commercial (ou retirer le responsable). */
export function AssignClientsDialog({ clients, managers, onClose, onDone }: {
  clients: Array<{ id: string; name: string; accountManager: AccountManagerRef | null }>;
  managers: AccountManagerDto[];
  onClose: () => void;
  onDone: (message: string) => void;
}) {
  const single = clients.length === 1 ? clients[0] : null;
  const [target, setTarget] = useState(single?.accountManager?.id ?? '');
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      for (const client of clients) await clientsApi.assign(client.id, target || null, reason.trim());
      const who = managers.find((m) => m.id === target)?.name;
      onDone(who
        ? `${single ? `« ${single.name} »` : `${clients.length} clients`} confié${single ? '' : 's'} à ${who}.`
        : `Responsable retiré pour ${single ? `« ${single.name} »` : `${clients.length} clients`}.`);
    } catch (err) {
      setError(errorMessage(err, 'Attribution impossible.'));
      setBusy(false);
    }
  };

  return (
    <Modal title={single ? 'Commercial responsable' : `Attribuer ${clients.length} clients`} eyebrow={single?.name ?? 'Portefeuille'}
      description="Le responsable reçoit les messages du client et un e-mail l’informe de l’attribution." onClose={onClose} closeDisabled={busy}>
      <form onSubmit={(e) => void submit(e)} className="space-y-4">
        {error && <Alert>{error}</Alert>}
        {!single && (
          <p className="max-h-28 overflow-auto rounded-md bg-slate-50 px-3 py-2 text-xs text-slate-600">{clients.map((c) => c.name).join(' · ')}</p>
        )}
        <Field label="Commercial responsable">
          <ManagerSelect managers={managers} value={target} onChange={setTarget} allowNone={Boolean(single?.accountManager)} />
        </Field>
        <Field label="Motif (facultatif)" hint="Conservé dans l’historique du client.">
          <input value={reason} maxLength={300} onChange={(e) => setReason(e.target.value)} className="form-control" placeholder="Secteur, zone, charge de travail…" />
        </Field>
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onClose} disabled={busy}>Annuler</button>
          <button type="submit" className="btn-primary" disabled={busy || (!target && !single?.accountManager)}>{busy ? 'Enregistrement…' : 'Valider'}</button>
        </div>
      </form>
    </Modal>
  );
}

/** ADMIN : transférer tout le portefeuille d'un commercial à un autre (départ, congé long…). */
export function ReassignPortfolioDialog({ from, managers, onClose, onDone }: {
  from: { id: string; name: string; clientCount: number };
  managers: AccountManagerDto[];
  onClose: () => void;
  onDone: (message: string) => void;
}) {
  const [target, setTarget] = useState('');
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const { data } = await clientsApi.reassign({ fromUserId: from.id, toUserId: target, reason: reason.trim() });
      onDone(`${data.moved} client(s) transféré(s) de ${from.name} à ${managers.find((m) => m.id === target)?.name ?? 'son successeur'}.`);
    } catch (err) {
      setError(errorMessage(err, 'Réaffectation impossible.'));
      setBusy(false);
    }
  };

  return (
    <Modal title="Réaffecter le portefeuille" eyebrow={from.name}
      description={`${from.clientCount} client(s) à transférer. Le nouveau responsable est prévenu par e-mail.`} onClose={onClose} closeDisabled={busy}>
      <form onSubmit={(e) => void submit(e)} className="space-y-4">
        {error && <Alert>{error}</Alert>}
        <Field label="Nouveau responsable">
          <ManagerSelect managers={managers} value={target} onChange={setTarget} exclude={from.id} />
        </Field>
        <Field label="Motif (facultatif)">
          <input value={reason} maxLength={300} onChange={(e) => setReason(e.target.value)} className="form-control" placeholder="Départ, congé, réorganisation…" />
        </Field>
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onClose} disabled={busy}>Annuler</button>
          <button type="submit" className="btn-primary" disabled={busy || !target}>{busy ? 'Transfert…' : 'Transférer les clients'}</button>
        </div>
      </form>
    </Modal>
  );
}

const SOURCE_TONE: Record<string, string> = {
  MANUAL: 'text-brand-700', CLAIM: 'text-success-700', AUTO: 'text-slate-500', BULK: 'text-violet-700', BACKFILL: 'text-slate-400',
};

/** Fiche client : responsable actuel, actions (changer / prendre en charge) et historique. */
export function ClientManagerCard({ client, onChanged, onError }: {
  client: { id: string; name: string; accountManager: AccountManagerRef | null; accountManagerSince: string | null };
  onChanged: (message: string) => void;
  onError: (message: string) => void;
}) {
  const user = useAuthStore((s) => s.user);
  const isAdmin = user?.role === 'ADMIN';
  const { managers, reload } = useAccountManagers(isAdmin);
  const [history, setHistory] = useState<ClientAssignmentDto[] | null>(null);
  const [open, setOpen] = useState(false);
  const [dialog, setDialog] = useState(false);
  const [busy, setBusy] = useState(false);
  const manager = client.accountManager;

  useEffect(() => {
    if (open) clientsApi.assignments(client.id).then(({ data }) => setHistory(data)).catch(() => setHistory([]));
  }, [open, client.id, manager?.id]);

  const claim = async () => {
    setBusy(true);
    try {
      await clientsApi.claim(client.id);
      onChanged(`Vous suivez désormais « ${client.name} ».`);
    } catch (err) {
      onError(errorMessage(err, 'Prise en charge impossible.'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="surface-card">
      <div className="flex flex-wrap items-center gap-3 px-4 py-3">
        {manager ? <Avatar name={manager.name} /> : (
          <span aria-hidden="true" className="grid h-9 w-9 place-items-center rounded-full border border-dashed border-warning-300 text-xs text-warning-700">?</span>
        )}
        <div className="min-w-0 flex-1">
          <p className="text-2xs font-semibold uppercase tracking-[0.12em] text-slate-400">Commercial responsable</p>
          {manager ? (
            <p className="text-sm font-semibold text-slate-900">
              {manager.name}{manager.id === user?.id && <span className="ml-1 text-xs font-semibold text-brand-600">(vous)</span>}
              {client.accountManagerSince && <span className="ml-2 text-xs font-normal text-slate-500">depuis le {fdate(client.accountManagerSince)}</span>}
            </p>
          ) : <p className="text-sm font-semibold text-warning-700">Aucun responsable : les messages du client sont envoyés aux commerciaux de ses dossiers.</p>}
        </div>
        <button type="button" className="btn-ghost !px-2.5 !py-1 text-xs" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          {open ? 'Masquer l’historique' : 'Historique'}
        </button>
        {isAdmin && <button type="button" className="btn-secondary !py-1.5 text-xs" onClick={() => setDialog(true)}>{manager ? 'Changer' : 'Attribuer'}</button>}
        {!isAdmin && user?.role === 'COMMERCIAL' && !manager && (
          <button type="button" className="btn-primary !py-1.5 text-xs" disabled={busy} onClick={() => void claim()}>{busy ? '…' : 'Prendre en charge'}</button>
        )}
      </div>
      {open && (
        <div className="border-t border-slate-100 px-4 py-3">
          {history === null ? <p className="text-xs text-slate-400">Chargement…</p> : history.length === 0 ? (
            <p className="text-xs text-slate-500">Aucun changement de responsable enregistré.</p>
          ) : (
            <ol className="space-y-2">
              {history.map((h) => (
                <li key={h.id} className="flex flex-wrap items-baseline gap-x-2 text-xs">
                  <span className="shrink-0 whitespace-nowrap font-mono text-slate-400">{fdatetime(h.createdAt)}</span>
                  <span className="text-slate-700">
                    {h.previous ? <><span className="text-slate-500">{h.previous.name}</span> → </> : null}
                    <strong>{h.new?.name ?? 'aucun responsable'}</strong>
                  </span>
                  <span className={`font-semibold ${SOURCE_TONE[h.source] ?? 'text-slate-500'}`}>{h.sourceLabel}</span>
                  {h.assignedBy && <span className="text-slate-400">par {h.assignedBy.name}</span>}
                  {h.reason && <span className="text-slate-500">· {h.reason}</span>}
                </li>
              ))}
            </ol>
          )}
        </div>
      )}
      {dialog && (
        <AssignClientsDialog clients={[client]} managers={managers} onClose={() => setDialog(false)}
          onDone={(message) => { setDialog(false); void reload(); onChanged(message); }} />
      )}
    </section>
  );
}

/** Tableau de bord (ADMIN, DG) : taille et activité de chaque portefeuille. */
export function PortfolioOverview() {
  const [rows, setRows] = useState<PortfolioStatDto[] | null>(null);
  useEffect(() => { clientsApi.portfolioStats().then(({ data }) => setRows(data)).catch(() => setRows([])); }, []);
  if (!rows || rows.length === 0) return null;
  const max = Math.max(1, ...rows.map((r) => r.invoicedYear));
  return (
    <section className="surface-card overflow-hidden">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-slate-100 px-5 py-3">
        <h2 className="text-sm font-semibold text-slate-900">Portefeuilles clients</h2>
        <span className="text-xs text-slate-500">Facturé net TTC depuis le 1er janvier · devis envoyés en attente</span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[620px] text-sm">
          <thead className="bg-slate-50 text-left text-2xs font-semibold uppercase tracking-wide text-slate-500">
            <tr><th className="px-5 py-2.5">Commercial</th><th className="px-3 py-2.5 text-right">Clients</th><th className="px-3 py-2.5">Facturé (année)</th><th className="px-5 py-2.5 text-right">Devis en attente</th></tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {rows.map((r) => (
              <tr key={r.id ?? 'none'} className={r.id ? '' : 'bg-warning-50/40'}>
                <td className="px-5 py-2.5">{r.id ? <ManagerChip manager={{ id: r.id, name: r.name }} /> : <span className="text-sm font-semibold text-warning-700">Sans responsable</span>}</td>
                <td className="px-3 py-2.5 text-right font-mono tabular-nums">{r.clientCount}</td>
                <td className="px-3 py-2.5">
                  <div className="flex items-center gap-3">
                    <span className="h-1.5 w-28 overflow-hidden rounded-full bg-slate-100"><span className="block h-full rounded-full bg-brand-600" style={{ width: `${(Math.max(0, r.invoicedYear) / max) * 100}%` }} /></span>
                    <span className="whitespace-nowrap font-mono tabular-nums text-slate-800">{fcfa(r.invoicedYear)}</span>
                  </div>
                </td>
                <td className="whitespace-nowrap px-5 py-2.5 text-right font-mono tabular-nums text-slate-700">
                  {r.pendingQuotes > 0 ? <>{fcfa(r.pendingAmount)} <span className="text-xs text-slate-400">({r.pendingQuotes})</span></> : <span className="text-slate-300">—</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
