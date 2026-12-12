import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { AppShell } from '../components/ui/AppShell';
import { useAutoRefresh } from '../hooks/useAutoRefresh';
import { Modal } from '../components/ui/Modal';
import { Alert, Badge, Empty, Loading } from '../components/sales/SalesUi';
import { Avatar, FilterTabs, Kpi, KpiGrid, ListCard, SearchField } from '../components/ui/ListKit';
import { ExportButtons } from '../components/ui/TableTools';
import { ShowMore, useShowMore } from '../components/ui/ShowMore';
import { confirmAction } from '../components/ui/ConfirmDialog';
import { useAuthStore } from '../store/authStore';
import { visitorApi } from '../services/api';
import type { VisitorInboxItem } from '../services/api';
import { fcfa, fdatetime } from '../utils/salesFormat';

const STATUSES = [
  ['ACCUSE_RECU', 'Accusé réception'],
  ['EN_QUALIFICATION', 'En cours d’étude'],
  ['EN_ATTENTE_CLIENT', 'Attente du client'],
  ['DEVIS_EN_PREPARATION', 'Devis en préparation'],
  ['DEVIS_ENVOYE', 'Devis transmis'],
  ['AJUSTEMENT_DEMANDE', 'Ajustement demandé'],
  ['ACCEPTE', 'Acceptée'],
  ['REFUSE', 'Refusée'],
  ['EXPIRE', 'Expirée'],
  ['CLOS', 'Clôturée'],
] as const;

const CLOSED = ['REFUSE', 'CLOS', 'EXPIRE'];
type RequestFilter = 'todo' | 'quoted' | 'won' | 'closed' | 'all';
const IN_FILTER: Record<RequestFilter, (r: VisitorInboxItem) => boolean> = {
  todo: (r) => !r.projectId && !CLOSED.includes(r.status) && r.status !== 'ACCEPTE',
  quoted: (r) => r.status === 'DEVIS_ENVOYE' || r.status === 'AJUSTEMENT_DEMANDE' || (Boolean(r.projectId) && !CLOSED.includes(r.status) && r.status !== 'ACCEPTE'),
  won: (r) => r.status === 'ACCEPTE',
  closed: (r) => CLOSED.includes(r.status),
  all: () => true,
};
const TONE: Record<string, 'slate' | 'blue' | 'amber' | 'green' | 'red'> = {
  ACCEPTE: 'green', REFUSE: 'red', EXPIRE: 'amber', CLOS: 'slate', DEVIS_ENVOYE: 'blue', AJUSTEMENT_DEMANDE: 'amber',
};
const grossTotal = (r: VisitorInboxItem) => r.plan.reduce((sum, line) => sum + Math.round(line.grossTotal * 100), 0) / 100;

export function VisitorRequestInboxPage() {
  return (
    <AppShell eyebrow="Espace commercial" title="Demandes">
      <VisitorRequestInboxContent />
    </AppShell>
  );
}

function VisitorRequestInboxContent() {
  const [requests, setRequests] = useState<VisitorInboxItem[]>([]);
  const [chosen, setFilter] = useState<RequestFilter | null>(null);
  // Par défaut : les demandes à traiter, ou toutes s'il n'y en a aucune.
  const filter: RequestFilter = chosen ?? (requests.some(IN_FILTER.todo) ? 'todo' : 'all');
  const [search, setSearch] = useState('');
  const shown = useMemo(() => {
    const q = search.trim().toLowerCase();
    return requests.filter((r) => IN_FILTER[filter](r)
      && (!q || `${r.reference} ${r.companyName} ${r.fullName} ${r.email} ${r.phone ?? ''}`.toLowerCase().includes(q)));
  }, [requests, filter, search]);
  const more = useShowMore(shown, 15);
  const count = (f: RequestFilter) => requests.filter(IN_FILTER[f]).length;
  const canWrite = useAuthStore((s) => s.user?.role) !== 'DG'; // le DG consulte sans modifier
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [converting, setConverting] = useState<VisitorInboxItem | null>(null);
  const [busy, setBusy] = useState(false);
  const [convertError, setConvertError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const navigate = useNavigate();

  const openConversion = (item: VisitorInboxItem) => {
    setConvertError(null);
    setConverting(item);
  };

  // Rien n'est créé avant la confirmation : « Annuler » laisse la demande intacte.
  const convert = async () => {
    if (!converting || busy) return;
    setBusy(true);
    setConvertError(null);
    try {
      const { data } = await visitorApi.toQuote(converting.reference, {});
      navigate(`/devis/${data.quoteId}`, { state: data.requesterWarning ? { portalWarning: data.requesterWarning } : undefined });
    } catch (err) {
      setConvertError(err instanceof Error ? err.message : 'Impossible de créer le devis.');
      setBusy(false);
    }
  };

  const removeRequest = async (item: VisitorInboxItem) => {
    if (!(await confirmAction({
      title: 'Supprimer la demande',
      message: `Supprimer la demande ${item.reference} de ${item.companyName} ? Elle ira dans la corbeille, d’où vous pourrez la restaurer ou la supprimer définitivement.`,
      confirmLabel: 'Supprimer',
    }))) return;
    setError(null);
    setNotice(null);
    try {
      await visitorApi.remove(item.reference);
      setRequests((current) => current.filter((r) => r.reference !== item.reference));
      setNotice(`La demande ${item.reference} a été déplacée dans la corbeille.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Suppression impossible.');
    }
  };

  const loadRequests = useCallback(async (silent = false) => {
    if (!silent) {
      setLoading(true);
      setError(null);
    }
    try {
      const { data } = await visitorApi.inbox();
      setRequests(data);
    } catch (err) {
      if (!silent) setError(err instanceof Error ? err.message : 'Impossible de charger les demandes.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void loadRequests(); }, [loadRequests]);
  useAutoRefresh(() => void loadRequests(true), 3000); // une nouvelle demande apparaît sans actualiser

  return (
    <main className="mx-auto max-w-[1440px] space-y-5 px-5 py-7 lg:px-8">
        <KpiGrid>
          <Kpi label="À traiter" value={count('todo')} hint="Pas encore transformées en devis" tone={count('todo') ? 'warning' : 'default'} onClick={() => setFilter('todo')} active={filter === 'todo'} />
          <Kpi label="Devis en cours" value={count('quoted')} hint="Dossier ouvert ou devis transmis" onClick={() => setFilter('quoted')} active={filter === 'quoted'} />
          <Kpi label="Acceptées" value={count('won')} hint="Devenues commandes" tone={count('won') ? 'success' : 'default'} onClick={() => setFilter('won')} active={filter === 'won'} />
          <Kpi label="Montant demandé" value={fcfa(requests.filter(IN_FILTER.todo).reduce((sum, r) => sum + grossTotal(r), 0))} hint="Sur les demandes à traiter (brut)" />
        </KpiGrid>

        {error && <Alert>{error}</Alert>}
        {notice && <Alert kind="success">{notice}</Alert>}

        <ListCard
          toolbar={<>
            <SearchField label="Rechercher une demande" value={search} onChange={setSearch} placeholder="Référence, entreprise, contact…" />
            <span className="hidden flex-1 lg:block" />
            <ExportButtons title="Demandes de devis" rows={shown} columns={[
              ['Référence', (r) => r.reference], ['Entreprise', (r) => r.companyName], ['Nom complet', (r) => r.fullName],
              ['E-mail', (r) => r.email], ['Téléphone', (r) => r.phone], ['Objectif', (r) => r.objective ?? r.brief.objective],
              ['Statut', (r) => statusLabel(r.status)],
              ['Envoyée le', (r) => (r.submittedAt ? fdatetime(r.submittedAt) : '')],
              ['Formats demandés', (r) => r.plan.map((l) => `${l.formatLabel} x${l.quantity}${l.airTime ? ` (vers ${l.airTime})` : ''}`).join(', ')],
              ['Montant brut', (r) => grossTotal(r)],
            ]} />
            <button type="button" onClick={() => void loadRequests()} disabled={loading} className="btn-secondary">Actualiser</button>
          </>}
          filters={<>
            <FilterTabs label="Filtrer les demandes" value={filter} onChange={setFilter} options={[
              { id: 'todo', label: 'À traiter', count: count('todo') }, { id: 'quoted', label: 'Devis en cours', count: count('quoted') },
              { id: 'won', label: 'Acceptées', count: count('won') }, { id: 'closed', label: 'Closes', count: count('closed') },
              { id: 'all', label: 'Toutes', count: requests.length },
            ]} />
            <p className="text-xs text-slate-500">Demandes envoyées depuis le site public et l’espace client.</p>
          </>}
          footer={!loading && shown.length > 0 && <>
            <span>{more.visible.length} sur {shown.length} demande(s)</span>
            <ShowMore more={more} className="!py-0" />
          </>}
        >
          {loading ? <div className="p-4"><Loading label="Chargement des demandes…" /></div> : shown.length === 0 ? (
            <div className="p-4">
              <Empty title={requests.length === 0 ? 'Aucune demande visiteur' : 'Rien dans ce filtre'}
                hint={requests.length === 0 ? 'Les demandes de devis publiques apparaîtront ici.' : 'Choisissez un autre filtre ou modifiez la recherche.'} />
            </div>
          ) : (
            <ul className="divide-y divide-slate-100 border-t border-slate-100">
              {more.visible.map((item) => {
                const currency = item.plan[0]?.currency ?? 'FCFA';
                const spots = item.plan.reduce((sum, l) => sum + l.quantity, 0);
                return (
                  <li key={item.reference} className="grid gap-3 px-4 py-4 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1.6fr)_auto] lg:items-center">
                    <div className="flex min-w-0 items-start gap-3">
                      <Avatar name={item.companyName} />
                      <div className="min-w-0">
                        <p className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                          <span className="truncate font-semibold text-slate-900">{item.companyName}</span>
                          <span className="font-mono text-2xs text-slate-400">{item.reference}</span>
                        </p>
                        <p className="truncate text-xs text-slate-500">
                          {item.fullName} · <a className="text-brand-600 hover:underline" href={`mailto:${encodeURIComponent(item.email)}`}>{item.email}</a>
                          {item.phone ? <> · <a className="hover:text-brand-600" href={`tel:${item.phone.replace(/\s/g, '')}`}>{item.phone}</a></> : null}
                        </p>
                        <p className="mt-0.5 text-2xs text-slate-400">{item.submittedAt ? `Reçue le ${fdatetime(item.submittedAt)}` : 'Date inconnue'}</p>
                      </div>
                    </div>
                    <div className="min-w-0">
                      <p className="truncate text-sm text-slate-700" title={item.objective ?? item.brief.objective}>
                        {item.objective ?? item.brief.objective}{item.brief.targetSegment ? <span className="text-slate-400"> · {item.brief.targetSegment}</span> : null}
                      </p>
                      {item.plan.length > 0 ? (
                        <p className="mt-1 flex flex-wrap items-center gap-1.5 text-2xs text-slate-500">
                          {item.plan.slice(0, 3).map((line, index) => (
                            <span key={`${line.formatId}-${index}`} className="rounded bg-slate-100 px-1.5 py-0.5">
                              {line.formatLabel} × {line.quantity}{line.airTime ? ` · ${line.airTime}` : ''}
                            </span>
                          ))}
                          {item.plan.length > 3 && <span>+{item.plan.length - 3} autre(s)</span>}
                          <span className="font-mono font-semibold text-slate-700">{fcfa(grossTotal(item), currency)}</span>
                          <span className="text-slate-400">· {spots} passage(s)</span>
                        </p>
                      ) : <p className="mt-1 text-2xs text-slate-400">Aucun format choisi</p>}
                    </div>
                    <div className="flex flex-wrap items-center gap-2 lg:justify-end">
                      <Badge label={statusLabel(item.status)} tone={TONE[item.status] ?? (item.projectId ? 'blue' : 'amber')} />
                      {item.projectId ? (
                        <Link to={`/projects/${item.projectId}`} className="btn-secondary !py-1.5 text-xs">Dossier {item.projectReference}</Link>
                      ) : canWrite && !CLOSED.includes(item.status) && (
                        <button type="button" onClick={() => openConversion(item)} className="btn-primary !py-1.5 text-xs">Transformer en devis</button>
                      )}
                      {canWrite && (
                        <button type="button" onClick={() => void removeRequest(item)} aria-label={`Supprimer la demande ${item.reference}`}
                          className="btn-ghost !px-2.5 !py-1 text-xs !text-danger-700">Supprimer</button>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </ListCard>

        {converting && (
          <Modal title="Transformer en devis" eyebrow={converting.reference} description={`${converting.companyName} · ${converting.fullName}`}
            onClose={() => setConverting(null)} closeDisabled={busy}>
            <div className="space-y-4">
              <dl className="grid gap-x-4 gap-y-1 text-sm text-slate-600 sm:grid-cols-2">
                <div><dt className="inline font-semibold">E-mail : </dt><dd className="inline break-all">{converting.email}</dd></div>
                {converting.phone && <div><dt className="inline font-semibold">Téléphone : </dt><dd className="inline">{converting.phone}</dd></div>}
                <div><dt className="inline font-semibold">Objectif : </dt><dd className="inline">{converting.objective ?? converting.brief.objective}</dd></div>
                {converting.brief.targetSegment && <div><dt className="inline font-semibold">Audience : </dt><dd className="inline">{converting.brief.targetSegment}</dd></div>}
                {converting.brief.budgetHT != null && <div><dt className="inline font-semibold">Budget : </dt><dd className="inline">{fcfa(Number(converting.brief.budgetHT), 'FCFA')}</dd></div>}
                {(converting.brief.periodStart || converting.brief.periodEnd) && <div><dt className="inline font-semibold">Période : </dt><dd className="inline">{converting.brief.periodStart ?? '…'} → {converting.brief.periodEnd ?? '…'}</dd></div>}
              </dl>
              {converting.plan.length === 0 ? (
                <Alert kind="warning">Cette demande ne contient aucun format : elle ne peut pas être transformée directement en devis.</Alert>
              ) : (
                <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200 px-3 text-sm">
                  {converting.plan.map((line, index) => (
                    <li key={`${line.formatId}-${index}`} className="flex justify-between gap-3 py-2">
                      <span>
                        <span className="font-semibold text-slate-800">{line.formatLabel}</span>
                        <span className="block text-xs text-slate-500">{line.channel} · {line.daypart} · {line.quantity} passage(s)</span>
                      </span>
                      <span className="shrink-0 font-semibold tabular-nums">{fcfa(line.grossTotal, line.currency)}</span>
                    </li>
                  ))}
                </ul>
              )}
              <p className="text-xs text-slate-500">La transformation crée un devis brouillon, aux tarifs de la grille en vigueur, que vous pourrez modifier avant de l’envoyer. Le demandeur ({converting.email}) reçoit en même temps une invitation à l’espace client, sauf si l’entreprise a déjà son compte ou si cette adresse est déjà le compte d’une autre entreprise (vous serez alors prévenu).</p>
              {convertError && <Alert>{convertError}</Alert>}
              <div className="flex justify-end gap-2 border-t border-slate-100 pt-4">
                <button type="button" className="btn-secondary" disabled={busy} onClick={() => setConverting(null)}>Annuler</button>
                <button type="button" className="btn-primary" disabled={busy || converting.plan.length === 0} onClick={() => void convert()}>
                  {busy ? 'Transformation…' : 'Transformer en devis'}
                </button>
              </div>
            </div>
          </Modal>
        )}
    </main>
  );
}

function statusLabel(status: string) {
  return STATUSES.find(([value]) => value === status)?.[1] ?? 'Nouvelle demande';
}
