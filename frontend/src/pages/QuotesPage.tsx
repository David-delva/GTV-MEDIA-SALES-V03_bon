import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { NewQuoteDialog } from '../components/sales/NewQuoteDialog';
import { ShowMore, useShowMore } from '../components/ui/ShowMore';
import { ExportButtons } from '../components/ui/TableTools';
import { QUOTE_COLUMNS } from '../utils/exportColumns';
import { AppShell } from '../components/ui/AppShell';
import { Alert, Empty, Loading, QuoteStatusBadge } from '../components/sales/SalesUi';
import { useAuthStore } from '../store/authStore';
import { useAutoRefresh } from '../hooks/useAutoRefresh';
import { quotesApi } from '../services/salesApi';
import { ApiError } from '../services/api';
import { ForceSendDialog } from '../components/sales/ForceSendDialog';
import type { QuoteDto } from '../services/salesApi';
import { errorMessage, fcfa, fdate, todayIso } from '../utils/salesFormat';
import { Avatar, FilterTabs, Kpi, KpiGrid, ListCard, SearchField, TABLE_HEAD } from '../components/ui/ListKit';
import { confirmAction } from '../components/ui/ConfirmDialog';

type QuoteFilter = 'all' | 'DRAFT' | 'SENT' | 'REFUSED' | 'EXPIRED';

/** Jours restants avant la fin de validité (négatif : dépassée). */
function daysLeft(validUntil: string | null): number | null {
  if (!validUntil) return null;
  return Math.round((Date.parse(`${validUntil}T12:00:00Z`) - Date.parse(`${todayIso()}T12:00:00Z`)) / 86_400_000);
}

export function QuotesPage() {
  const role = useAuthStore((s) => s.user?.role);
  const canWrite = role === 'ADMIN' || role === 'COMMERCIAL';
  const navigate = useNavigate();
  const [fullMessage, setFullMessage] = useState<string | null>(null);
  const [params, setParams] = useSearchParams();
  const creating = canWrite && params.get('nouveau') === '1';
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [quotes, setQuotes] = useState<QuoteDto[]>([]);
  const [status, setStatus] = useState<QuoteFilter>('all');
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (silent = false) => {
    if (!silent) {
      setLoading(true);
      setError(null);
    }
    try {
      const { data } = await quotesApi.list({ q: search.trim() || undefined });
      setQuotes(data);
    } catch (err) {
      if (!silent) setError(errorMessage(err, 'Impossible de charger les devis.'));
    } finally {
      setLoading(false);
    }
  }, [search]);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 250);
    return () => window.clearTimeout(timer);
  }, [load]);
  useAutoRefresh(() => void load(true));

  const act = async (id: string, key: string, action: () => Promise<string | null>) => {
    setBusy(`${key}:${id}`);
    setError(null);
    setNotice(null);
    try {
      setNotice(await action());
      await load();
    } catch (err) {
      setError(errorMessage(err, 'Action impossible.'));
    } finally {
      setBusy(null);
    }
  };

  const send = (q: QuoteDto) => act(q.id, 'send', async () => {
    let data;
    try {
      data = (await quotesApi.send(q.id)).data;
    } catch (err) {
      if (err instanceof ApiError && err.code === 'SLOT_FULL') setFullMessage(err.message);
      throw err;
    }
    setFullMessage(null);
    const sent = data.emailSent
      ? `Devis ${q.reference} envoyé à ${q.clientEmail} avec son PDF.`
      : `Devis ${q.reference} marqué comme envoyé (pas d’e-mail sur la fiche client : remettez le PDF en main propre).`;
    return data.portalWarning ? `${sent} Attention, espace client : ${data.portalWarning}` : sent;
  });

  const remove = async (q: QuoteDto) => {
    if (!(await confirmAction({ message: `Voulez-vous vraiment supprimer le devis ${q.reference} (${q.clientName}) ? Vous pourrez le restaurer depuis la corbeille.` }))) return;
    void act(q.id, 'delete', async () => {
      await quotesApi.remove(q.id);
      return `Devis ${q.reference} supprimé.`;
    });
  };

  const counts = useMemo(() => {
    const by = (st: string) => quotes.filter((q) => q.status === st);
    return {
      all: quotes.length, DRAFT: by('DRAFT').length, SENT: by('SENT').length,
      REFUSED: by('REFUSED').length, EXPIRED: by('EXPIRED').length,
      sentAmount: by('SENT').reduce((sum, q) => sum + q.totalTtc, 0),
      openAmount: quotes.filter((q) => q.status === 'DRAFT' || q.status === 'SENT').reduce((sum, q) => sum + q.totalTtc, 0),
      expiring: by('SENT').filter((q) => { const d = daysLeft(q.validUntil); return d !== null && d >= 0 && d <= 7; }).length,
    };
  }, [quotes]);
  const filtered = useMemo(() => (status === 'all' ? quotes : quotes.filter((q) => q.status === status)), [quotes, status]);
  const more = useShowMore(filtered, 15);

  return (
    <AppShell eyebrow="Vente" title="Devis">
      <main className="mx-auto max-w-[1440px] space-y-5 px-5 py-7 lg:px-8">
        <KpiGrid>
          <Kpi label="Devis en cours" value={counts.all} hint={`${fcfa(counts.openAmount)} en jeu`} onClick={() => setStatus('all')} active={status === 'all'} />
          <Kpi label="En attente du client" value={counts.SENT} hint={fcfa(counts.sentAmount)} onClick={() => setStatus('SENT')} active={status === 'SENT'} />
          <Kpi label="Brouillons à envoyer" value={counts.DRAFT} hint="Pas encore transmis" onClick={() => setStatus('DRAFT')} active={status === 'DRAFT'} />
          <Kpi label="Expirent sous 7 jours" value={counts.expiring} hint="Relancer le client" tone={counts.expiring > 0 ? 'warning' : 'default'} />
        </KpiGrid>

        {error && <Alert>{error}</Alert>}
        {notice && <Alert kind="success">{notice}</Alert>}

        <ListCard
          toolbar={<>
            <SearchField label="Rechercher un devis" value={search} onChange={setSearch} placeholder="Référence, client, dossier…" />
            <span className="hidden flex-1 lg:block" />
            <ExportButtons title="Devis" columns={QUOTE_COLUMNS} rows={filtered} />
            {canWrite && <button type="button" className="btn-primary" onClick={() => setParams({ nouveau: '1' })}>+ Nouveau devis</button>}
          </>}
          filters={<>
            <FilterTabs label="Filtrer par statut" value={status} onChange={setStatus} options={[
              { id: 'all', label: 'Tous', count: counts.all }, { id: 'DRAFT', label: 'Brouillons', count: counts.DRAFT },
              { id: 'SENT', label: 'Envoyés', count: counts.SENT }, { id: 'REFUSED', label: 'Refusés', count: counts.REFUSED },
              { id: 'EXPIRED', label: 'Expirés', count: counts.EXPIRED },
            ]} />
            <p className="text-xs text-slate-500">
              Accepté par le client, un devis devient une <Link to="/projects" className="font-semibold text-brand-600 hover:underline">commande</Link>.
            </p>
          </>}
          footer={!loading && filtered.length > 0 && <>
            <span>{more.visible.length} sur {filtered.length} devis</span>
            <ShowMore more={more} className="!py-0" />
          </>}
        >
          {loading ? <div className="p-4"><Loading label="Chargement des devis…" /></div> : filtered.length === 0 ? (
            <div className="p-4">
              <Empty title={quotes.length === 0 ? 'Aucun devis en cours' : 'Aucun devis dans ce filtre'}
                hint={quotes.length === 0 ? 'Créez un devis, transformez une demande de visiteur ou générez le devis d’une commande.' : 'Choisissez un autre statut ou modifiez la recherche.'} />
            </div>
          ) : (
            <div className="overflow-x-auto border-t border-slate-100">
              <table className="w-full min-w-[900px] text-sm">
                <thead className={TABLE_HEAD}>
                  <tr>
                    <th className="px-4 py-2.5">Devis</th>
                    <th className="px-3 py-2.5">Client · dossier</th>
                    <th className="px-3 py-2.5 text-right">Montant TTC</th>
                    <th className="px-3 py-2.5">Envoi · validité</th>
                    <th className="px-3 py-2.5">Statut</th>
                    {canWrite && <th className="px-4 py-2.5"><span className="sr-only">Actions</span></th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {more.visible.map((q) => {
                    const left = q.status === 'SENT' ? daysLeft(q.validUntil) : null;
                    return (
                      <tr key={q.id}>
                        <td className="whitespace-nowrap px-4 py-3">
                          <Link to={`/devis/${q.id}`} className="font-mono text-xs font-semibold text-brand-600 hover:underline">{q.reference}</Link>
                          <div className="text-2xs text-slate-400">v{q.version} · {q.ownerName}</div>
                        </td>
                        <td className="px-3 py-3">
                          <div className="flex items-center gap-3">
                            <Avatar name={q.clientName} size="sm" />
                            <div className="min-w-0">
                              <Link to={`/clients/${q.clientId}`} className="block truncate font-semibold text-slate-900 hover:text-brand-600">{q.clientName}</Link>
                              {q.projectId
                                ? <Link to={`/projects/${q.projectId}`} className="block max-w-[220px] truncate text-xs text-slate-500 hover:text-brand-600">{q.projectTitle}</Link>
                                : <span className="block max-w-[220px] truncate text-xs text-slate-500">{q.projectTitle} · sans dossier</span>}
                            </div>
                          </div>
                        </td>
                        <td className="whitespace-nowrap px-3 py-3 text-right">
                          <span className="block font-mono font-semibold tabular-nums text-slate-900">{fcfa(q.totalTtc, q.currency)}</span>
                          <span className="block text-2xs tabular-nums text-slate-400">HT {fcfa(q.totalHt, q.currency)}</span>
                        </td>
                        <td className="whitespace-nowrap px-3 py-3 text-xs">
                          {q.sentAt ? <span className="text-slate-600">Envoyé le {fdate(q.sentAt)}</span> : <span className="text-slate-400">Non envoyé</span>}
                          {q.validUntil && (
                            <div className={`text-2xs ${left !== null && left >= 0 && left <= 7 ? 'font-medium text-warning-700' : 'text-slate-400'}`}>
                              Expire le {fdate(q.validUntil)}{left !== null && left >= 0 ? ` · ${left === 0 ? 'expire aujourd’hui' : `${left} j`}` : ''}
                            </div>
                          )}
                        </td>
                        <td className="px-3 py-3">
                          <QuoteStatusBadge status={q.status} />
                          {q.invoice && (
                            <Link to={`/factures/${q.invoice.id}`} className="mt-1 block text-2xs font-semibold text-success-700 hover:underline">{q.invoice.reference}</Link>
                          )}
                        </td>
                        {canWrite && (
                          <td className="whitespace-nowrap px-4 py-3">
                            <div className="flex items-center justify-end gap-1">
                              {(q.status === 'DRAFT' || q.status === 'SENT') && (
                                <button type="button" disabled={busy !== null} onClick={() => void send(q)} className="btn-ghost !px-2.5 !py-1 text-xs !text-success-700">
                                  {busy === `send:${q.id}` ? 'Envoi…' : q.status === 'SENT' ? 'Renvoyer' : 'Envoyer'}
                                </button>
                              )}
                              <button type="button" disabled={busy !== null} onClick={() => void remove(q)} className="btn-ghost !px-2.5 !py-1 text-xs !text-danger-700">Supprimer</button>
                            </div>
                          </td>
                        )}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </ListCard>
        {fullMessage && (
          <ForceSendDialog message={fullMessage} onClose={() => { setFullMessage(null); setError(null); }} />
        )}
        {creating && (
          <NewQuoteDialog initialClientId={params.get('client') ?? undefined} onClose={() => setParams({})}
            onCreated={(quoteId) => navigate(`/devis/${quoteId}`)} />
        )}
      </main>
    </AppShell>
  );
}
