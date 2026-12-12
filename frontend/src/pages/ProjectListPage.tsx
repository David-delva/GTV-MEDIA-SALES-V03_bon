// =============================================================================
// GTV Media Sales — Page : ProjectListPage
// Liste des projets du commercial connecté (ou tous pour ADMIN).
// =============================================================================

import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { clientsApi, projectsApi, type ClientDto, type ProjectDto } from '../services/api';
import { AppShell } from '../components/ui/AppShell';
import { Link, useNavigate } from 'react-router-dom';
import { useAuthStore } from '../store/authStore';
import { invoicesApi, quotesApi, type QuoteDto } from '../services/salesApi';
import { useAutoRefresh } from '../hooks/useAutoRefresh';
import { ExportButtons } from '../components/ui/TableTools';
import { PROJECT_COLUMNS } from '../utils/exportColumns';
import { ShowMore, useShowMore } from '../components/ui/ShowMore';
import { errorMessage, fcfa, fdate, fdatetime, fnum } from '../utils/salesFormat';
import { Alert, Badge, Empty, Loading } from '../components/sales/SalesUi';
import { Avatar, FilterTabs, Kpi, KpiGrid, ListCard, SearchField, TABLE_HEAD } from '../components/ui/ListKit';
import { Fcfa } from '../components/ui/FormInputs';

const STATUS_LABELS: Record<string, [string, 'slate' | 'blue' | 'amber' | 'green' | 'red']> = {
  DRAFT: ['En préparation', 'slate'],
  SUBMITTED: ['Devis à établir', 'blue'],
  NEGOTIATION: ['Devis envoyé', 'amber'],
  CLOSED_WON: ['Commande acceptée', 'green'],
  CLOSED_LOST: ['Refusée', 'red'],
};

type View = 'orders' | 'toBill' | 'toSend' | 'prep';
const IN_VIEW: Record<View, (row: OrderRow) => boolean> = {
  orders: (r) => r.order !== null,
  toBill: (r) => r.order !== null && !r.order.invoice,
  toSend: (r) => Boolean(r.order?.invoice && !r.order.invoice.sentAt),
  prep: (r) => r.order === null,
};

/** Ligne du tableau : un projet, ou la commande née d'un devis sans projet. */
type OrderRow = ProjectDto & { direct?: boolean };

const rowLink = (row: OrderRow) => (row.direct ? `/devis/${row.id}` : `/projects/${row.id}`);

function directOrderRow(q: QuoteDto): OrderRow {
  return {
    direct: true, id: q.id, reference: q.reference, title: q.projectTitle, clientId: q.clientId,
    clientName: q.clientName, ownerId: '', ownerName: q.ownerName ?? '', status: 'CLOSED_WON',
    campaignStart: null, campaignEnd: null, budgetTarget: null, rateCardId: '', scoringSnapshot: null,
    createdAt: q.createdAt, updatedAt: q.createdAt,
    order: {
      quoteId: q.id, quoteReference: q.reference, totalTtc: q.totalTtc, currency: q.currency,
      acceptedAt: q.clientDecisionAt,
      invoice: q.invoice ? { ...q.invoice, totalTtc: q.totalTtc, amountPaid: 0 } : null,
    },
  };
}

async function loadRows(): Promise<OrderRow[]> {
  const [projects, direct] = await Promise.all([projectsApi.list(), quotesApi.list({ scope: 'orders' })]);
  const rows: OrderRow[] = [...projects.data, ...direct.data.map(directOrderRow)];
  // dernières commandes acceptées en tête
  const key = (row: OrderRow) => row.order?.acceptedAt ?? row.createdAt;
  return rows.sort((a, b) => key(b).localeCompare(key(a)));
}

export function ProjectListPage() {
  const navigate = useNavigate();
  const user = useAuthStore((state) => state.user);
  const [projects, setProjects] = useState<OrderRow[]>([]);
  const [loading, setLoading]   = useState(true);
  const [error, setError]       = useState<string | null>(null);
  const [clients, setClients] = useState<ClientDto[]>([]);
  const [clientError, setClientError] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [title, setTitle] = useState('');
  const [clientId, setClientId] = useState('');
  const [campaignStart, setCampaignStart] = useState('');
  const [campaignEnd, setCampaignEnd] = useState('');
  const [budgetTarget, setBudgetTarget] = useState('');
  const [newClientOpen, setNewClientOpen] = useState(false);
  const [newClientName, setNewClientName] = useState('');
  const [newClientSector, setNewClientSector] = useState('');
  const [creatingClient, setCreatingClient] = useState(false);
  const [search, setSearch] = useState('');
  const [tab, setTab] = useState<View>('orders');
  const [billing, setBilling] = useState<string | null>(null);
  const canWrite = user?.role === 'COMMERCIAL' || user?.role === 'ADMIN';

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return projects.filter((p) => IN_VIEW[tab](p) && (!q || `${p.reference} ${p.title} ${p.clientName ?? ''}`.toLowerCase().includes(q)));
  }, [projects, search, tab]);
  const more = useShowMore(filtered, 15);
  const count = (view: View) => projects.filter(IN_VIEW[view]).length;
  const ordersTotal = projects.reduce((sum, p) => sum + (p.order?.totalTtc ?? 0), 0);
  const toBillTotal = projects.filter(IN_VIEW.toBill).reduce((sum, p) => sum + (p.order?.totalTtc ?? 0), 0);

  const invoiceOrder = async (p: ProjectDto) => {
    if (!p.order) return;
    setBilling(p.id);
    setError(null);
    try {
      const { data } = await invoicesApi.createFromQuote(p.order.quoteId);
      navigate(`/factures/${data.id}`);
    } catch (err) {
      setError(errorMessage(err, 'Impossible d’émettre la facture.'));
      setBilling(null);
    }
  };

  const handleCreateClient = async () => {
    const name = newClientName.trim();
    if (!name) {
      setCreateError('Saisissez le nom du nouvel annonceur.');
      return;
    }
    setCreatingClient(true);
    setCreateError(null);
    try {
      const { data } = await clientsApi.create({ name, sector: newClientSector.trim() || null });
      setClients((current) => [...current, data].sort((a, b) => a.name.localeCompare(b.name, 'fr')));
      setClientId(data.id);
      setClientError(null);
      setNewClientOpen(false);
      setNewClientName('');
      setNewClientSector('');
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : "L'annonceur n'a pas pu être créé.");
    } finally {
      setCreatingClient(false);
    }
  };

  useEffect(() => {
    loadRows()
      .then(setProjects)
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false));
  }, []);
  // une acceptation faite par le client apparaît sans recharger la page
  useAutoRefresh(() => { loadRows().then(setProjects).catch(() => undefined); });

  useEffect(() => {
    clientsApi.list()
      .then(({ data }) => {
        setClients(data);
        if (data.length) setClientId(data[0].id);
      })
      .catch((err: Error) => setClientError(err.message));
  }, []);

  const handleCreate = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setCreateError(null);
    const trimmedTitle = title.trim();
    if (!trimmedTitle || !clientId) {
      setCreateError('Renseignez le titre du projet et sélectionnez un annonceur.');
      return;
    }
    if (campaignStart && campaignEnd && campaignEnd < campaignStart) {
      setCreateError('La date de fin doit être postérieure ou égale à la date de début.');
      return;
    }

    const parsedBudget = budgetTarget === '' ? undefined : Number(budgetTarget);
    if (parsedBudget !== undefined && (!Number.isFinite(parsedBudget) || parsedBudget < 0)) {
      setCreateError('Le budget cible doit être un nombre positif.');
      return;
    }

    setCreating(true);
    try {
      const { data } = await projectsApi.create({
        title: trimmedTitle,
        clientId,
        ...(campaignStart ? { campaignStart } : {}),
        ...(campaignEnd ? { campaignEnd } : {}),
        ...(parsedBudget !== undefined ? { budgetTarget: parsedBudget } : {}),
      });
      navigate(`/projects/${data.id}`);
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : 'La création du projet a échoué.');
    } finally {
      setCreating(false);
    }
  };

  const closeCreate = () => {
    if (creating) return;
    setCreateOpen(false);
    setCreateError(null);
  };

  return (
    <AppShell eyebrow="Espace commercial" title="Commandes">
      <main className="mx-auto max-w-[1440px] space-y-5 px-5 py-7 lg:px-8">
        <KpiGrid>
          <Kpi label="Commandes acceptées" value={count('orders')} hint={`${fcfa(ordersTotal)} TTC`} onClick={() => setTab('orders')} active={tab === 'orders'} />
          <Kpi label="À facturer" value={count('toBill')} hint={fcfa(toBillTotal)} tone={count('toBill') ? 'warning' : 'default'} onClick={() => setTab('toBill')} active={tab === 'toBill'} />
          <Kpi label="Factures à envoyer" value={count('toSend')} hint="Émises, pas encore transmises" tone={count('toSend') ? 'warning' : 'default'} onClick={() => setTab('toSend')} active={tab === 'toSend'} />
          <Kpi label="En préparation" value={count('prep')} hint="Dossiers sans devis accepté" onClick={() => setTab('prep')} active={tab === 'prep'} />
        </KpiGrid>

        {error && <Alert>{error}</Alert>}

        <ListCard
          toolbar={<>
            <SearchField label="Rechercher une commande" value={search} onChange={setSearch} placeholder="Référence, titre, client…" />
            <span className="hidden flex-1 lg:block" />
            <ExportButtons title={tab === 'prep' ? 'Projets en préparation' : 'Commandes'} columns={PROJECT_COLUMNS} rows={filtered} />
            {canWrite && (
              <button type="button" className="btn-primary" onClick={() => { setCreateError(null); setCreateOpen(true); }}>+ Nouvelle commande</button>
            )}
          </>}
          filters={<>
            <FilterTabs label="Type de commande" value={tab} onChange={setTab} options={[
              { id: 'orders', label: 'Acceptées', count: count('orders') }, { id: 'toBill', label: 'À facturer', count: count('toBill') },
              { id: 'toSend', label: 'Facture à envoyer', count: count('toSend') }, { id: 'prep', label: 'En préparation', count: count('prep') },
            ]} />
            <p className="text-xs text-slate-500">Une commande naît quand le client accepte un devis : facturez-la puis envoyez la facture.</p>
          </>}
          footer={!loading && filtered.length > 0 && <>
            <span>{more.visible.length} sur {filtered.length} {tab === 'prep' ? 'dossier(s)' : 'commande(s)'}</span>
            <ShowMore more={more} className="!py-0" />
          </>}
        >
          {loading ? <div className="p-4"><Loading label="Chargement des commandes…" /></div> : filtered.length === 0 ? (
            <div className="p-4">
              <Empty title={projects.length === 0 ? 'Aucune commande pour le moment' : 'Rien dans cette vue'}
                hint={projects.length === 0 ? 'Les devis acceptés par les clients apparaîtront ici.' : 'Choisissez un autre filtre ou modifiez la recherche.'} />
            </div>
          ) : (
            <div className="overflow-x-auto border-t border-slate-100">
              <table className="w-full min-w-[960px] text-sm">
                <thead className={TABLE_HEAD}>
                  <tr>
                    <th className="px-4 py-2.5">Référence</th>
                    <th className="px-3 py-2.5">Commande · annonceur</th>
                    <th className="px-3 py-2.5">{tab === 'prep' ? 'Créée le' : 'Acceptée le'}</th>
                    <th className="px-3 py-2.5 text-right">{tab === 'prep' ? 'Budget cible' : 'Montant TTC'}</th>
                    <th className="px-3 py-2.5">{tab === 'prep' ? 'Début' : 'Facture'}</th>
                    <th className="px-3 py-2.5">Statut</th>
                    <th className="px-4 py-2.5"><span className="sr-only">Actions</span></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {more.visible.map((p) => {
                    const [label, tone] = STATUS_LABELS[p.status] ?? [p.status, 'slate'];
                    return (
                      <tr key={p.id}>
                        <td className="whitespace-nowrap px-4 py-3">
                          <Link to={rowLink(p)} className="font-mono text-xs font-semibold text-brand-600 hover:underline">{p.reference}</Link>
                          {p.order && p.order.quoteReference !== p.reference && <div className="font-mono text-2xs text-slate-400">{p.order.quoteReference}</div>}
                        </td>
                        <td className="px-3 py-3">
                          <div className="flex items-center gap-3">
                            <Avatar name={p.clientName ?? '?'} size="sm" />
                            <div className="min-w-0">
                              <Link to={rowLink(p)} className="block max-w-[360px] truncate font-semibold text-slate-900 hover:text-brand-600">{p.title}</Link>
                              {p.clientId ? <Link to={`/clients/${p.clientId}`} className="block truncate text-xs text-slate-500 hover:text-brand-600">{p.clientName}</Link>
                                : <span className="block truncate text-xs text-slate-500">{p.clientName}</span>}
                            </div>
                          </div>
                        </td>
                        <td className="whitespace-nowrap px-3 py-3 text-xs text-slate-500">{fdatetime(p.order?.acceptedAt ?? p.createdAt)}</td>
                        <td className="whitespace-nowrap px-3 py-3 text-right font-mono font-semibold tabular-nums text-slate-900">
                          {p.order ? fcfa(p.order.totalTtc, p.order.currency) : p.budgetTarget ? `${fnum(p.budgetTarget)} FCFA` : <span className="text-slate-400">—</span>}
                        </td>
                        <td className="px-3 py-3 text-xs text-slate-500">
                          {p.order ? <InvoiceCell p={p} /> : (p.campaignStart ? fdate(p.campaignStart) : '—')}
                        </td>
                        <td className="px-3 py-3"><Badge label={label} tone={tone} /></td>
                        <td className="whitespace-nowrap px-4 py-3">
                          <div className="flex items-center justify-end gap-1">
                            {p.order && canWrite && !p.order.invoice && (
                              <button type="button" disabled={billing !== null} onClick={() => void invoiceOrder(p)} className="btn-primary !py-1.5 text-xs">
                                {billing === p.id ? 'Émission…' : 'Facturer'}
                              </button>
                            )}
                            {p.order?.invoice && canWrite && !p.order.invoice.sentAt && (
                              <Link to={`/factures/${p.order.invoice.id}`} className="btn-primary !py-1.5 text-xs">Envoyer la facture</Link>
                            )}
                            <Link to={rowLink(p)} className="btn-ghost !px-2.5 !py-1 text-xs">Ouvrir</Link>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </ListCard>
      </main>

      {createOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) closeCreate();
          }}
        >
          <section
            role="dialog"
            aria-modal="true"
            aria-labelledby="create-project-title"
            className="max-h-[calc(100vh-2rem)] w-full max-w-xl overflow-y-auto rounded-2xl bg-white shadow-2xl"
          >
            <header className="flex items-start justify-between border-b border-slate-100 px-4 py-5 sm:px-6">
              <div>
                <p className="text-2xs font-semibold uppercase tracking-[0.08em] text-gtv-green">Espace commercial</p>
                <h2 id="create-project-title" className="mt-1 text-xl font-semibold text-slate-900">Nouveau projet</h2>
                <p className="mt-1 text-sm text-slate-500">Les dates et le budget peuvent être complétés ultérieurement.</p>
              </div>
              <button
                type="button"
                onClick={closeCreate}
                disabled={creating}
                aria-label="Fermer"
                className="rounded-lg px-2 py-1 text-xl text-slate-400 transition hover:bg-slate-100 hover:text-slate-700 disabled:opacity-50"
              >
                ×
              </button>
            </header>

            <form onSubmit={handleCreate} className="space-y-4 px-4 py-5 sm:px-6">
              <div>
                <label htmlFor="project-title" className="mb-1.5 block text-sm font-semibold text-slate-700">Titre du projet *</label>
                <input
                  id="project-title"
                  autoFocus
                  required
                  maxLength={200}
                  value={title}
                  onChange={(event) => setTitle(event.target.value)}
                  className="form-control"
                  placeholder="Ex. Campagne de fin d’année"
                />
              </div>

              <div>
                <label htmlFor="project-client" className="mb-1.5 block text-sm font-semibold text-slate-700">Annonceur *</label>
                {clientError ? (
                  <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{clientError}</p>
                ) : clients.length === 0 && !newClientOpen ? (
                  <p className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">
                    Aucun annonceur disponible : créez-en un ci-dessous.
                  </p>
                ) : clients.length === 0 ? null : (
                  <select
                    id="project-client"
                    required
                    value={clientId}
                    onChange={(event) => setClientId(event.target.value)}
                    className="form-control"
                  >
                    {clients.map((client) => (
                      <option key={client.id} value={client.id}>
                        {client.name}{client.sector ? ` · ${client.sector}` : ''}
                      </option>
                    ))}
                  </select>
                )}
                {(() => {
                  const manager = clients.find((c) => c.id === clientId)?.accountManager;
                  return manager && manager.id !== user?.id ? (
                    <p className="mt-2 rounded-lg border border-warning-200 bg-warning-50 px-3 py-2 text-xs text-warning-800">
                      Ce client est suivi par <strong>{manager.name}</strong>. Vous pouvez ouvrir le dossier : {manager.name.split(' ')[0]} en sera informé(e).
                    </p>
                  ) : null;
                })()}
                {newClientOpen ? (
                  <div className="mt-2 grid gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3 sm:grid-cols-[1fr_140px]">
                    <input
                      aria-label="Nom du nouvel annonceur"
                      maxLength={150}
                      value={newClientName}
                      onChange={(event) => setNewClientName(event.target.value)}
                      placeholder="Nom de l’annonceur"
                      className="form-control !min-h-[38px] !py-1.5"
                    />
                    <input
                      aria-label="Secteur du nouvel annonceur"
                      data-kind="letters"
                      maxLength={50}
                      value={newClientSector}
                      onChange={(event) => setNewClientSector(event.target.value)}
                      placeholder="Secteur (facultatif)"
                      className="form-control !min-h-[38px] !py-1.5"
                    />
                    <div className="flex gap-2 sm:col-span-2">
                      <button
                        type="button"
                        onClick={() => void handleCreateClient()}
                        disabled={creatingClient}
                        className="h-9 rounded-lg bg-slate-900 px-3 text-xs font-semibold text-white hover:bg-slate-700 disabled:opacity-50"
                      >
                        {creatingClient ? 'Création…' : 'Créer l’annonceur'}
                      </button>
                      <button
                        type="button"
                        onClick={() => setNewClientOpen(false)}
                        className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 hover:bg-slate-50"
                      >
                        Annuler
                      </button>
                    </div>
                  </div>
                ) : (
                  <button
                    type="button"
                    onClick={() => setNewClientOpen(true)}
                    className="mt-2 text-xs font-semibold text-brand-600 hover:underline"
                  >
                    + Nouvel annonceur
                  </button>
                )}
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label htmlFor="campaign-start" className="mb-1.5 block text-sm font-semibold text-slate-700">Début de campagne</label>
                  <input
                    id="campaign-start"
                    type="date"
                    value={campaignStart}
                    onChange={(event) => setCampaignStart(event.target.value)}
                    className="form-control"
                  />
                </div>
                <div>
                  <label htmlFor="campaign-end" className="mb-1.5 block text-sm font-semibold text-slate-700">Fin de campagne</label>
                  <input
                    id="campaign-end"
                    type="date"
                    min={campaignStart || undefined}
                    value={campaignEnd}
                    onChange={(event) => setCampaignEnd(event.target.value)}
                    className="form-control"
                  />
                </div>
              </div>

              <div>
                <label htmlFor="project-budget" className="mb-1.5 block text-sm font-semibold text-slate-700">Budget cible</label>
                <Fcfa>
                  <input
                    id="project-budget"
                    type="number"
                    min="0"
                    step="0.01"
                    value={budgetTarget}
                    onChange={(event) => setBudgetTarget(event.target.value)}
                    className="form-control !pr-14"
                    placeholder="Facultatif"
                  />
                </Fcfa>
              </div>

              {createError && (
                <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-sm text-red-700">
                  {createError}
                </p>
              )}

              <footer className="flex justify-end gap-3 border-t border-slate-100 pt-4">
                <button
                  type="button"
                  onClick={closeCreate}
                  disabled={creating}
                  className="h-10 rounded-lg border border-slate-200 px-4 text-sm font-semibold text-slate-600 transition hover:bg-slate-50 disabled:opacity-50"
                >
                  Annuler
                </button>
                <button
                  type="submit"
                  disabled={creating || !clientId || Boolean(clientError)}
                  className="h-10 rounded-lg bg-brand-600 px-5 text-sm font-semibold text-white transition hover:bg-brand-800 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {creating ? 'Création…' : 'Créer le projet'}
                </button>
              </footer>
            </form>
          </section>
        </div>
      )}
    </AppShell>
  );
}

const INVOICE_LABEL: Record<string, string> = {
  ISSUED: 'Émise', PARTIALLY_PAID: 'Partiellement payée', PAID: 'Payée',
};

function InvoiceCell({ p }: { p: ProjectDto }) {
  const invoice = p.order?.invoice;
  if (!invoice) return <span className="font-semibold text-warning-700">À facturer</span>;
  return (
    <div>
      <Link to={`/factures/${invoice.id}`} className="font-mono font-semibold text-brand-600 hover:underline">{invoice.reference}</Link>
      <div className="text-2xs text-slate-500">
        {INVOICE_LABEL[invoice.status] ?? invoice.status}{invoice.sentAt ? ' · envoyée' : ' · à envoyer'}
      </div>
    </div>
  );
}
