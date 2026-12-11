// =============================================================================
// GTV Media Sales — Page : ProjectListPage
// Liste des projets du commercial connecté (ou tous pour ADMIN).
// =============================================================================

import React, { useEffect, useMemo, useState, type FormEvent } from 'react';
import { clientsApi, projectsApi, type ClientDto, type ProjectDto } from '../services/api';
import { AppShell } from '../components/ui/AppShell';
import { Link, useNavigate } from 'react-router-dom';
import { useAuthStore } from '../store/authStore';
import { invoicesApi, quotesApi, type QuoteDto } from '../services/salesApi';
import { useAutoRefresh } from '../hooks/useAutoRefresh';
import { ExportButtons } from '../components/ui/TableTools';
import { PROJECT_COLUMNS } from '../utils/exportColumns';
import { ShowMore, useShowMore } from '../components/ui/ShowMore';
import { errorMessage, fcfa, fdatetime } from '../utils/salesFormat';
import { Fcfa } from '../components/ui/FormInputs';

const STATUS_LABELS: Record<string, { label: string; color: string }> = {
  DRAFT:        { label: 'En préparation', color: 'bg-slate-100 text-slate-600' },
  SUBMITTED:    { label: 'Devis à établir', color: 'bg-gtv-blue-light/10 text-gtv-blue-dark' },
  NEGOTIATION:  { label: 'Devis envoyé',  color: 'bg-amber-100 text-amber-700' },
  CLOSED_WON:   { label: 'Commande acceptée', color: 'bg-emerald-100 text-emerald-700' },
  CLOSED_LOST:  { label: 'Refusée',       color: 'bg-red-100 text-red-600' },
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
  const [tab, setTab] = useState<'orders' | 'prep'>('orders');
  const [billing, setBilling] = useState<string | null>(null);
  const canWrite = user?.role === 'COMMERCIAL' || user?.role === 'ADMIN';

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return projects.filter((p) =>
      (tab === 'orders' ? p.order !== null : p.order === null) &&
      (!q || `${p.reference} ${p.title} ${p.clientName ?? ''}`.toLowerCase().includes(q))
    );
  }, [projects, search, tab]);
  const more = useShowMore(filtered);
  const orderCount = projects.filter((p) => p.order !== null).length;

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
      <main className="mx-auto max-w-6xl px-5 py-7 lg:px-8">
        <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
          <p className="text-sm text-slate-500">
            {orderCount > 0
              ? `${orderCount} commande${orderCount > 1 ? 's' : ''} acceptée${orderCount > 1 ? 's' : ''} par les clients : émettez la facture puis envoyez-la pour encaisser.`
              : 'Une commande naît quand le client accepte un devis.'}
          </p>
          {canWrite && (
            <button
              type="button"
              onClick={() => {
                setCreateError(null);
                setCreateOpen(true);
              }}
              className="inline-flex h-10 items-center rounded-lg bg-brand-600 px-4 text-sm font-semibold text-white shadow-sm transition hover:bg-brand-800"
            >
              + Nouvelle commande
            </button>
          )}
        </div>
        {!loading && projects.length > 0 && (
          <div className="mb-4 flex flex-wrap gap-3">
            <label className="sr-only" htmlFor="project-search">Rechercher un projet</label>
            <input
              id="project-search"
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Rechercher (référence, titre, client)…"
              className="form-control !min-h-[38px] min-w-0 flex-1 !py-1.5 sm:max-w-sm"
            />
            <div className="flex rounded-lg bg-white p-1 ring-1 ring-slate-200" role="group" aria-label="Type de commande">
              <button type="button" aria-pressed={tab === 'orders'} onClick={() => setTab('orders')}
                className={`rounded-md px-3 py-1.5 text-xs font-semibold ${tab === 'orders' ? 'bg-brand-600 text-white' : 'text-slate-600 hover:bg-slate-50'}`}>
                Commandes acceptées ({orderCount})
              </button>
              <button type="button" aria-pressed={tab === 'prep'} onClick={() => setTab('prep')}
                className={`rounded-md px-3 py-1.5 text-xs font-semibold ${tab === 'prep' ? 'bg-brand-600 text-white' : 'text-slate-600 hover:bg-slate-50'}`}>
                En préparation ({projects.length - orderCount})
              </button>
            </div>
          </div>
        )}

        {!loading && filtered.length > 0 && (
          <ExportButtons title={tab === 'orders' ? 'Commandes' : 'Projets en préparation'} columns={PROJECT_COLUMNS} rows={filtered} className="mb-3" />
        )}

        {!loading && projects.length > 0 && filtered.length === 0 && (
          <div className="surface-card py-10 text-center text-sm text-slate-500">Aucune commande dans cette vue.</div>
        )}

        {loading && (
          <div className="flex justify-center py-16">
            <div className="w-6 h-6 border-2 border-gtv-blue-light border-t-transparent rounded-full animate-spin" />
          </div>
        )}

        {error && (
          <div role="alert" className="bg-red-50 border border-red-200 rounded p-4 text-red-700 text-sm">
            {error}
          </div>
        )}

        {!loading && !error && projects.length === 0 && (
          <div className="surface-card py-16 text-center">
            <div className="mx-auto mb-4 grid h-12 w-12 place-items-center rounded-full bg-slate-100 text-xl text-slate-400">+</div>
            <p className="text-base font-semibold text-slate-700">Aucune commande pour le moment</p>
            <p className="mt-1 text-sm text-slate-400">Les devis acceptés par les clients apparaîtront ici.</p>
          </div>
        )}

        {!loading && filtered.length > 0 && (
          <div className="surface-card hidden overflow-x-auto lg:block">
            <table className="w-full text-sm">
              <thead className="bg-slate-50/80 text-2xs font-semibold uppercase tracking-[0.08em] text-slate-500">
                <tr>
                  <th className="px-4 py-3 text-left">Référence</th>
                  <th className="px-4 py-3 text-left">Titre</th>
                  <th className="px-4 py-3 text-left">Annonceur</th>
                  <th className="px-4 py-3 text-left">Créée le</th>
                  <th className="px-4 py-3 text-center">Statut</th>
                  <th className="px-4 py-3 text-right">{tab === 'orders' ? 'Montant TTC' : 'Budget cible'}</th>
                  <th className="px-4 py-3 text-left">{tab === 'orders' ? 'Facture' : 'Début'}</th>
                  <th className="px-4 py-3" />
                </tr>
              </thead>
              <tbody>
                {more.visible.map((p) => {
                  const statusMeta = STATUS_LABELS[p.status] ?? { label: p.status, color: 'bg-slate-100 text-slate-600' };
                  return (
                    <tr key={p.id} className="border-t border-slate-100 transition hover:bg-ink-50">
                      <td className="px-4 py-3 font-mono text-xs text-slate-500">{p.reference}</td>
                      <td className="px-4 py-3 font-medium">{p.title}</td>
                      <td className="px-4 py-3 text-xs text-slate-600">{p.clientName}</td>
                      <td className="px-4 py-3 text-xs text-slate-500">{fdatetime(p.createdAt)}</td>
                      <td className="px-4 py-3 text-center">
                        <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${statusMeta.color}`}>
                          {statusMeta.label}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right font-mono text-xs">
                        {p.order ? fcfa(p.order.totalTtc, p.order.currency) : p.budgetTarget ? `${fmt(p.budgetTarget)} FCFA` : '—'}
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-500">
                        {p.order ? <InvoiceCell p={p} /> : (p.campaignStart ?? '—')}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-right">
                        {p.order && canWrite && !p.order.invoice && (
                          <button type="button" disabled={billing !== null} onClick={() => void invoiceOrder(p)}
                            className="mr-2 inline-flex h-8 items-center rounded-md bg-gtv-green px-3 text-xs font-semibold text-white hover:bg-success-700 disabled:opacity-50">
                            {billing === p.id ? 'Émission…' : 'Facturer'}
                          </button>
                        )}
                        {p.order?.invoice && canWrite && !p.order.invoice.sentAt && (
                          <Link to={`/factures/${p.order.invoice.id}`}
                            className="mr-2 inline-flex h-8 items-center rounded-md bg-brand-600 px-3 text-xs font-semibold text-white hover:bg-brand-800">
                            Envoyer la facture
                          </Link>
                        )}
                        <Link
                          to={rowLink(p)}
                          className="inline-flex h-8 items-center rounded-md border border-slate-200 px-3 text-xs font-semibold text-brand-600 transition hover:border-brand-600/30 hover:bg-brand-50"
                        >
                          Ouvrir
                        </Link>
                      </td>
                    </tr>
                  );
                })}
                <ShowMore more={more} colSpan={8} />
              </tbody>
            </table>
          </div>
        )}

        {!loading && !error && filtered.length > 0 && (
          <div className="space-y-3 lg:hidden">
            {more.visible.map((project) => {
              const statusMeta = STATUS_LABELS[project.status] ?? { label: project.status, color: 'bg-slate-100 text-slate-600' };
              return (
                <article key={project.id} className="surface-card min-w-0 p-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="font-mono text-2xs text-slate-400">{project.reference}</p>
                      <h2 className="mt-1 break-words font-semibold text-slate-900">{project.title}</h2>
                      <p className="mt-0.5 text-xs text-slate-500">{project.clientName}</p>
                      <p className="mt-0.5 text-2xs text-slate-400">Créée le {fdatetime(project.createdAt)}</p>
                    </div>
                    <span className={`shrink-0 rounded-full px-2 py-1 text-2xs font-medium ${statusMeta.color}`}>
                      {statusMeta.label}
                    </span>
                  </div>
                  <dl className="mt-4 grid grid-cols-2 gap-3 border-t border-slate-100 pt-3">
                    <div>
                      <dt className="text-2xs font-semibold uppercase tracking-wide text-slate-400">{project.order ? 'Montant TTC' : 'Budget cible'}</dt>
                      <dd className="mt-1 text-sm font-semibold text-slate-700">{project.order ? fcfa(project.order.totalTtc, project.order.currency) : project.budgetTarget ? `${fmt(project.budgetTarget)} FCFA` : '—'}</dd>
                    </div>
                    <div>
                      <dt className="text-2xs font-semibold uppercase tracking-wide text-slate-400">Début de campagne</dt>
                      <dd className="mt-1 text-sm text-slate-700">{project.campaignStart ?? '—'}</dd>
                    </div>
                  </dl>
                  <Link
                    to={rowLink(project)}
                    className="mt-4 inline-flex h-10 w-full items-center justify-center rounded-lg border border-slate-200 text-sm font-semibold text-brand-600 transition hover:border-brand-600/30 hover:bg-brand-50"
                  >
                    Ouvrir la commande
                  </Link>
                  {project.order && canWrite && !project.order.invoice && (
                    <button type="button" disabled={billing !== null} onClick={() => void invoiceOrder(project)}
                      className="mt-2 inline-flex h-10 w-full items-center justify-center rounded-lg bg-gtv-green text-sm font-semibold text-white disabled:opacity-50">
                      {billing === project.id ? 'Émission…' : 'Facturer cette commande'}
                    </button>
                  )}
                  {project.order?.invoice && (
                    <Link to={`/factures/${project.order.invoice.id}`} className="mt-2 inline-flex h-10 w-full items-center justify-center rounded-lg bg-brand-600 text-sm font-semibold text-white">
                      Facture {project.order.invoice.reference}{project.order.invoice.sentAt ? '' : ' · à envoyer'}
                    </Link>
                  )}
                </article>
              );
            })}
          </div>
        )}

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
  if (!invoice) return <span className="font-semibold text-amber-700">À facturer</span>;
  return (
    <div>
      <Link to={`/factures/${invoice.id}`} className="font-mono font-semibold text-brand-600 hover:underline">{invoice.reference}</Link>
      <div className="text-2xs text-slate-500">
        {INVOICE_LABEL[invoice.status] ?? invoice.status}{invoice.sentAt ? ' · envoyée' : ' · à envoyer'}
      </div>
    </div>
  );
}

const fmt = (n: number) =>
  new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 }).format(n);
