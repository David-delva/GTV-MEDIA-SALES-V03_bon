import React, { useCallback, useEffect, useState } from 'react';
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
import { errorMessage, fcfa, fdate, QUOTE_STATUS, fdatetime } from '../utils/salesFormat';
import { confirmAction } from '../components/ui/ConfirmDialog';

export function QuotesPage() {
  const role = useAuthStore((s) => s.user?.role);
  const canWrite = role === 'ADMIN' || role === 'COMMERCIAL';
  const navigate = useNavigate();
  const isAdmin = role === 'ADMIN';
  const [full, setFull] = useState<{ quote: QuoteDto; message: string; refused: boolean } | null>(null);
  const [params, setParams] = useSearchParams();
  const creating = canWrite && params.get('nouveau') === '1';
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [quotes, setQuotes] = useState<QuoteDto[]>([]);
  const more = useShowMore(quotes);
  const [status, setStatus] = useState('');
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (silent = false) => {
    if (!silent) {
      setLoading(true);
      setError(null);
    }
    try {
      const { data } = await quotesApi.list({ status: status || undefined, q: search.trim() || undefined });
      setQuotes(data);
    } catch (err) {
      if (!silent) setError(errorMessage(err, 'Impossible de charger les devis.'));
    } finally {
      setLoading(false);
    }
  }, [status, search]);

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

  const send = (q: QuoteDto, forceReason?: string) => act(q.id, 'send', async () => {
    let data;
    try {
      data = (await quotesApi.send(q.id, forceReason)).data;
    } catch (err) {
      if (isAdmin && err instanceof ApiError && err.code === 'SLOT_FULL') setFull({ quote: q, message: err.message, refused: Boolean(forceReason) });
      throw err;
    }
    setFull(null);
    return data.emailSent
      ? `Devis ${q.reference} envoyé à ${q.clientEmail} avec son PDF.`
      : `Devis ${q.reference} marqué comme envoyé (pas d’e-mail sur la fiche client : remettez le PDF en main propre).`;
  });

  const remove = async (q: QuoteDto) => {
    if (!(await confirmAction({ message: `Voulez-vous vraiment supprimer le devis ${q.reference} (${q.clientName}) ? Vous pourrez le restaurer depuis la corbeille.` }))) return;
    void act(q.id, 'delete', async () => {
      await quotesApi.remove(q.id);
      return `Devis ${q.reference} supprimé.`;
    });
  };

  const pending = quotes.filter((q) => q.status === 'SENT');

  return (
    <AppShell eyebrow="Vente" title="Devis">
      <main className="mx-auto max-w-[1440px] px-5 py-7 lg:px-8">
        <p className="mb-5 text-sm text-slate-500">
          Créez un devis directement pour un client, ou depuis une demande ou une commande : modifiez-le, envoyez-le ou supprimez-le.
          Dès que le client accepte, le devis passe automatiquement dans <Link to="/projects" className="font-bold text-[#0055B8] hover:underline">« Commandes »</Link>.
          {pending.length > 0 && <> {pending.length} devis attend{pending.length > 1 ? 'ent' : ''} une réponse du client.</>}
        </p>
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          {canWrite ? <button type="button" className="btn-primary" onClick={() => setParams({ nouveau: '1' })}>+ Nouveau devis</button> : <span />}
          <ExportButtons title="Devis" columns={QUOTE_COLUMNS} rows={quotes} />
        </div>
        <div className="mb-4 flex flex-col gap-3 sm:flex-row">
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Rechercher (référence, client, projet)…"
            aria-label="Rechercher un devis"
            className="form-control sm:max-w-sm"
          />
          <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Filtrer par statut" className="form-control sm:max-w-[220px]">
            <option value="">Tous les statuts</option>
            {Object.entries(QUOTE_STATUS).filter(([value]) => value !== 'ACCEPTED' && value !== 'REPLACED').map(([value, [label]]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </div>
        {error && <div className="mb-4"><Alert>{error}</Alert></div>}
        {notice && <div className="mb-4"><Alert kind="success">{notice}</Alert></div>}
        {loading ? <Loading label="Chargement des devis…" /> : quotes.length === 0 ? (
          <Empty title="Aucun devis en cours" hint="Créez un nouveau devis, transformez une demande de visiteur ou générez le devis d’une commande." />
        ) : (
          <div className="surface-card overflow-x-auto">
            <table className="w-full min-w-[1180px] text-sm">
              <thead className="bg-slate-50 text-left text-[11px] font-bold uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-4 py-3">Devis</th>
                  <th className="px-4 py-3">Client</th>
                  <th className="px-4 py-3">Dossier</th>
                  <th className="px-4 py-3 text-right">Total HT</th>
                  <th className="px-4 py-3 text-right">TVA</th>
                  <th className="px-4 py-3 text-right">Total TTC</th>
                  <th className="px-4 py-3">Créé / envoyé le</th>
                  <th className="px-4 py-3">Validité</th>
                  <th className="px-4 py-3">Statut</th>
                  {canWrite && <th className="px-4 py-3 text-right">Actions</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {more.visible.map((q) => (
                  <tr key={q.id} className="hover:bg-slate-50/70">
                    <td className="whitespace-nowrap px-4 py-3">
                      <Link to={`/devis/${q.id}`} className="font-mono text-xs font-bold text-[#0055B8] hover:underline">{q.reference}</Link>
                      <div className="text-[11px] text-slate-400">v{q.version} · {q.ownerName}</div>
                    </td>
                    <td className="px-4 py-3 font-semibold text-slate-700">
                      <Link to={`/clients/${q.clientId}`} className="hover:underline">{q.clientName}</Link>
                    </td>
                    <td className="px-4 py-3 text-slate-600">
                      {q.projectId
                        ? <Link to={`/projects/${q.projectId}`} className="hover:underline">{q.projectTitle}</Link>
                        : <>{q.projectTitle}<div className="text-[11px] text-slate-400">Sans projet</div></>}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums text-slate-600">{fcfa(q.totalHt, q.currency)}</td>
                    <td className="px-4 py-3 text-right tabular-nums text-slate-600">{fcfa(q.totalTva, q.currency)}<div className="text-[11px] text-slate-400">{q.tvaRate} %</div></td>
                    <td className="px-4 py-3 text-right font-semibold tabular-nums text-slate-800">{fcfa(q.totalTtc, q.currency)}</td>
                    <td className="whitespace-nowrap px-4 py-3 text-xs text-slate-500">
                      <div>Créé : {fdatetime(q.createdAt)}</div>
                      <div>Envoyé : {fdatetime(q.sentAt)}</div>
                    </td>
                    <td className="px-4 py-3 text-slate-500">{q.validUntil ? fdate(q.validUntil) : '—'}</td>
                    <td className="px-4 py-3">
                      <QuoteStatusBadge status={q.status} />
                      {q.invoice && (
                        <Link to={`/factures/${q.invoice.id}`} className="ml-2 text-[11px] font-bold text-[#009A44] hover:underline">{q.invoice.reference}</Link>
                      )}
                    </td>
                    {canWrite && (
                      <td className="whitespace-nowrap px-4 py-3 text-right text-xs font-bold">
                        <Link to={`/devis/${q.id}`} className="text-[#0055B8] hover:underline">Modifier</Link>
                        {q.status === 'DRAFT' || q.status === 'SENT' ? (
                          <button type="button" disabled={busy !== null} onClick={() => void send(q)}
                            className="ml-3 text-[#009A44] hover:underline disabled:opacity-40">
                            {busy === `send:${q.id}` ? 'Envoi…' : q.status === 'SENT' ? 'Renvoyer' : 'Envoyer'}
                          </button>
                        ) : null}
                        <button type="button" disabled={busy !== null} onClick={() => void remove(q)}
                          className="ml-3 text-red-600 hover:underline disabled:opacity-40">Supprimer</button>
                      </td>
                    )}
                  </tr>
                ))}
                <ShowMore more={more} colSpan={canWrite ? 10 : 9} />
              </tbody>
            </table>
          </div>
        )}
        {full && (
          <ForceSendDialog message={full.message} refused={full.refused} busy={busy !== null} onClose={() => { setFull(null); setError(null); }}
            onConfirm={(reason) => void send(full.quote, reason)} />
        )}
        {creating && (
          <NewQuoteDialog initialClientId={params.get('client') ?? undefined} onClose={() => setParams({})}
            onCreated={(quoteId) => navigate(`/devis/${quoteId}`)} />
        )}
      </main>
    </AppShell>
  );
}
